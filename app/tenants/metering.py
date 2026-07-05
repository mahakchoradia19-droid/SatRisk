from __future__ import annotations

import json
import threading
import time
from collections import defaultdict, deque
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.config.settings import get_settings


class QuotaExceededError(Exception):
    """Raised when an organization is over its monthly call quota."""


class RateLimitExceededError(Exception):
    """Raised when an organization exceeds its per-minute rate limit."""


class UsageMeter:
    """Per-organization API usage counters with quota and rate-limit enforcement.

    Monthly counters persist to a JSON file so quotas survive restarts; the
    per-minute sliding window is in-memory only, which is the right trade-off
    for a single-process deployment.
    """

    def __init__(self, data_dir: str | None = None):
        self._lock = threading.RLock()
        self._dir = Path(data_dir or get_settings().data_dir)
        self._path = self._dir / "usage.json"
        # {org_id: {"YYYY-MM": {"total": int, "endpoints": {endpoint: int}}}}
        self._usage: dict[str, dict[str, Any]] = {}
        self._recent: dict[str, deque[float]] = defaultdict(deque)
        self._load()

    def record(
        self,
        org_id: str,
        endpoint: str,
        monthly_quota: int | None,
        rate_per_minute: int,
    ) -> None:
        """Record one call, raising before counting when a limit is already hit."""
        now = time.monotonic()
        month = _current_month()
        with self._lock:
            window = self._recent[org_id]
            while window and now - window[0] > 60:
                window.popleft()
            if len(window) >= rate_per_minute:
                raise RateLimitExceededError(
                    f"Rate limit of {rate_per_minute} calls/minute exceeded. Retry shortly."
                )

            month_usage = self._usage.setdefault(org_id, {}).setdefault(
                month, {"total": 0, "endpoints": {}}
            )
            if monthly_quota is not None and month_usage["total"] >= monthly_quota:
                raise QuotaExceededError(
                    f"Monthly quota of {monthly_quota} calls reached. Upgrade the plan to continue."
                )

            window.append(now)
            month_usage["total"] += 1
            month_usage["endpoints"][endpoint] = month_usage["endpoints"].get(endpoint, 0) + 1
            self._persist()

    def usage_report(self, org_id: str, monthly_quota: int | None = None) -> dict[str, Any]:
        month = _current_month()
        with self._lock:
            month_usage = self._usage.get(org_id, {}).get(month, {"total": 0, "endpoints": {}})
            return {
                "org_id": org_id,
                "month": month,
                "calls_used": month_usage["total"],
                "monthly_quota": monthly_quota,
                "calls_remaining": (
                    max(0, monthly_quota - month_usage["total"]) if monthly_quota is not None else None
                ),
                "endpoints": dict(sorted(month_usage["endpoints"].items(), key=lambda kv: -kv[1])),
            }

    def _load(self) -> None:
        if self._path.exists():
            try:
                self._usage = json.loads(self._path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                self._usage = {}

    def _persist(self) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(self._usage, indent=2), encoding="utf-8")


def _current_month() -> str:
    return datetime.now(UTC).strftime("%Y-%m")


usage_meter = UsageMeter()
