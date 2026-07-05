from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from app.config.settings import get_settings
from app.portfolio.models import Portfolio, portfolio_from_dict


class PortfolioStore:
    """Thread-safe portfolio store persisted as a JSON file.

    Keeps the platform runnable with zero external services; PostGIS remains the
    system of record for analysis geometries.
    """

    def __init__(self, data_dir: str | None = None):
        self._lock = threading.RLock()
        self._dir = Path(data_dir or get_settings().data_dir)
        self._path = self._dir / "portfolios.json"
        self._snapshots_path = self._dir / "portfolio_snapshots.json"
        self._portfolios: dict[str, Portfolio] = {}
        self._snapshots: dict[str, dict[str, Any]] = {}
        self._load()

    def save(self, portfolio: Portfolio) -> Portfolio:
        with self._lock:
            self._portfolios[portfolio.portfolio_id] = portfolio
            self._persist()
        return portfolio

    def get(self, portfolio_id: str) -> Portfolio | None:
        with self._lock:
            return self._portfolios.get(portfolio_id)

    def list(self, org_id: str | None = None) -> list[Portfolio]:
        with self._lock:
            items = list(self._portfolios.values())
        if org_id is not None:
            items = [item for item in items if item.org_id == org_id]
        return sorted(items, key=lambda item: item.created_at, reverse=True)

    def delete(self, portfolio_id: str) -> bool:
        with self._lock:
            removed = self._portfolios.pop(portfolio_id, None)
            self._snapshots.pop(portfolio_id, None)
            if removed:
                self._persist()
        return removed is not None

    def save_snapshot(self, portfolio_id: str, snapshot: dict[str, Any]) -> None:
        """Store the latest batch-analysis snapshot and append to bounded history."""
        with self._lock:
            record = self._snapshots.setdefault(portfolio_id, {"latest": None, "history": []})
            record["latest"] = snapshot
            record["history"].append(
                {
                    "scanned_at": snapshot.get("scanned_at"),
                    "summary": snapshot.get("summary"),
                }
            )
            record["history"] = record["history"][-100:]
            self._persist()

    def latest_snapshot(self, portfolio_id: str) -> dict[str, Any] | None:
        with self._lock:
            record = self._snapshots.get(portfolio_id)
            return record.get("latest") if record else None

    def snapshot_history(self, portfolio_id: str) -> list[dict[str, Any]]:
        with self._lock:
            record = self._snapshots.get(portfolio_id)
            return list(record.get("history", [])) if record else []

    def _load(self) -> None:
        if self._path.exists():
            try:
                data = json.loads(self._path.read_text(encoding="utf-8"))
                self._portfolios = {
                    item["portfolio_id"]: portfolio_from_dict(item) for item in data.get("portfolios", [])
                }
            except (json.JSONDecodeError, KeyError, TypeError):
                self._portfolios = {}
        if self._snapshots_path.exists():
            try:
                self._snapshots = json.loads(self._snapshots_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                self._snapshots = {}

    def _persist(self) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        payload = {"portfolios": [portfolio.to_dict() for portfolio in self._portfolios.values()]}
        self._path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        self._snapshots_path.write_text(json.dumps(self._snapshots, indent=2), encoding="utf-8")


portfolio_store = PortfolioStore()
