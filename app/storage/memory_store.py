from __future__ import annotations

from copy import deepcopy
from typing import Any


class InMemoryAnalysisStore:
    def __init__(self) -> None:
        self._items: dict[str, dict[str, Any]] = {}

    def save(self, analysis: dict[str, Any]) -> dict[str, Any]:
        asset_id = analysis["asset"]["asset_id"]
        self._items[asset_id] = deepcopy(analysis)
        return analysis

    def get(self, asset_id: str) -> dict[str, Any] | None:
        item = self._items.get(asset_id)
        return deepcopy(item) if item else None

    def list(self) -> list[dict[str, Any]]:
        return [deepcopy(item) for item in self._items.values()]

