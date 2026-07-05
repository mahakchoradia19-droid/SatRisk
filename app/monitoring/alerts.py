from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.config.settings import get_settings


class AlertStore:
    """Thread-safe alert store persisted as a JSON file, with best-effort webhook delivery."""

    def __init__(self, data_dir: str | None = None, webhook_url: str | None = None):
        settings = get_settings()
        self._lock = threading.RLock()
        self._dir = Path(data_dir or settings.data_dir)
        self._path = self._dir / "alerts.json"
        self._webhook_url = webhook_url if webhook_url is not None else settings.alert_webhook_url
        self._alerts: list[dict[str, Any]] = []
        self._load()

    def create(
        self,
        org_id: str,
        portfolio_id: str,
        portfolio_name: str,
        change: dict[str, Any],
    ) -> dict[str, Any]:
        alert = {
            "alert_id": uuid.uuid4().hex[:12],
            "org_id": org_id,
            "portfolio_id": portfolio_id,
            "portfolio_name": portfolio_name,
            "asset_id": change.get("asset_id"),
            "asset_name": change.get("asset_name"),
            "change_type": change.get("change_type"),
            "previous_score": change.get("previous_score"),
            "current_score": change.get("current_score"),
            "previous_level": change.get("previous_level"),
            "current_level": change.get("current_level"),
            "score_delta": change.get("score_delta"),
            "message": _alert_message(portfolio_name, change),
            "created_at": datetime.now(UTC).isoformat(),
            "acknowledged": False,
            "webhook_delivered": False,
        }
        alert["webhook_delivered"] = self._deliver_webhook(alert)
        with self._lock:
            self._alerts.append(alert)
            self._alerts = self._alerts[-5000:]
            self._persist()
        return alert

    def list(
        self,
        org_id: str | None = None,
        portfolio_id: str | None = None,
        include_acknowledged: bool = True,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        with self._lock:
            alerts = list(self._alerts)
        if org_id is not None:
            alerts = [alert for alert in alerts if alert["org_id"] == org_id]
        if portfolio_id is not None:
            alerts = [alert for alert in alerts if alert["portfolio_id"] == portfolio_id]
        if not include_acknowledged:
            alerts = [alert for alert in alerts if not alert["acknowledged"]]
        return sorted(alerts, key=lambda alert: alert["created_at"], reverse=True)[:limit]

    def acknowledge(self, alert_id: str) -> dict[str, Any] | None:
        with self._lock:
            for alert in self._alerts:
                if alert["alert_id"] == alert_id:
                    alert["acknowledged"] = True
                    self._persist()
                    return alert
        return None

    def _deliver_webhook(self, alert: dict[str, Any]) -> bool:
        if not self._webhook_url:
            return False
        try:
            request = urllib.request.Request(
                self._webhook_url,
                data=json.dumps(alert).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=10) as response:
                return 200 <= response.status < 300
        except (urllib.error.URLError, OSError, ValueError):
            return False

    def _load(self) -> None:
        if self._path.exists():
            try:
                self._alerts = json.loads(self._path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                self._alerts = []

    def _persist(self) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(self._alerts, indent=2), encoding="utf-8")


def _alert_message(portfolio_name: str, change: dict[str, Any]) -> str:
    asset = change.get("asset_name") or change.get("asset_id")
    if change.get("change_type") == "new_asset":
        return (
            f"[{portfolio_name}] New asset '{asset}' entered monitoring at "
            f"risk level {change.get('current_level')} (score {change.get('current_score')})."
        )
    direction = "increased" if (change.get("score_delta") or 0) > 0 else "decreased"
    return (
        f"[{portfolio_name}] Risk for '{asset}' {direction} from "
        f"{change.get('previous_score')} ({change.get('previous_level')}) to "
        f"{change.get('current_score')} ({change.get('current_level')})."
    )


alert_store = AlertStore()
