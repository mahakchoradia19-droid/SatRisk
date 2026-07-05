from __future__ import annotations

import threading
from datetime import UTC, datetime
from typing import Any

from app.config.settings import get_settings
from app.monitoring.alerts import AlertStore, alert_store
from app.portfolio.models import Portfolio
from app.portfolio.service import diff_snapshots, run_portfolio_analysis
from app.portfolio.store import PortfolioStore, portfolio_store


class MonitoringScheduler:
    """Re-scans monitored portfolios on an interval and raises alerts on risk changes.

    A risk change is alert-worthy when the risk level changes or the score moves by
    at least `monitor_score_delta` points. New satellite passes for an AOI arrive
    every few days, so the default interval is hours, not seconds.
    """

    def __init__(
        self,
        store: PortfolioStore | None = None,
        alerts: AlertStore | None = None,
        interval_seconds: int | None = None,
        score_delta_threshold: int | None = None,
    ):
        settings = get_settings()
        self._store = store or portfolio_store
        self._alerts = alerts or alert_store
        self._interval = interval_seconds or settings.monitor_interval_seconds
        self._score_delta = (
            score_delta_threshold if score_delta_threshold is not None else settings.monitor_score_delta
        )
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_cycle: dict[str, Any] | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, name="portfolio-monitor", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()

    def status(self) -> dict[str, Any]:
        monitored = [p.portfolio_id for p in self._store.list() if p.monitoring_enabled]
        return {
            "running": bool(self._thread and self._thread.is_alive()),
            "interval_seconds": self._interval,
            "score_delta_threshold": self._score_delta,
            "monitored_portfolios": monitored,
            "last_cycle": self._last_cycle,
        }

    def scan_portfolio(self, portfolio: Portfolio) -> dict[str, Any]:
        """Scan one portfolio now, diff against the previous snapshot, raise alerts."""
        previous = self._store.latest_snapshot(portfolio.portfolio_id)
        current = run_portfolio_analysis(portfolio, store=self._store)
        changes = diff_snapshots(previous, current)
        alerts = [
            self._alerts.create(portfolio.org_id, portfolio.portfolio_id, portfolio.name, change)
            for change in changes
            if self._is_alert_worthy(change)
        ]
        return {
            "portfolio_id": portfolio.portfolio_id,
            "scanned_at": current["scanned_at"],
            "summary": current["summary"],
            "changes_detected": len(changes),
            "alerts_raised": len(alerts),
            "alerts": alerts,
        }

    def run_cycle(self) -> dict[str, Any]:
        """Scan every monitoring-enabled portfolio once. Used by the loop and tests."""
        results = []
        for portfolio in self._store.list():
            if not portfolio.monitoring_enabled:
                continue
            try:
                results.append(self.scan_portfolio(portfolio))
            except Exception as exc:  # noqa: BLE001 - one portfolio must not stop the cycle.
                results.append({"portfolio_id": portfolio.portfolio_id, "error": str(exc)})
        self._last_cycle = {
            "completed_at": datetime.now(UTC).isoformat(),
            "portfolios_scanned": len(results),
            "alerts_raised": sum(item.get("alerts_raised", 0) for item in results),
        }
        return {"results": results, **self._last_cycle}

    def _is_alert_worthy(self, change: dict[str, Any]) -> bool:
        if change.get("change_type") == "new_asset":
            return True
        if change.get("previous_level") != change.get("current_level"):
            return True
        return abs(change.get("score_delta") or 0) >= self._score_delta

    def _loop(self) -> None:
        while not self._stop_event.wait(self._interval):
            self.run_cycle()


monitoring_scheduler = MonitoringScheduler()
