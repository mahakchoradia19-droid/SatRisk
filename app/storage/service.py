from __future__ import annotations

from typing import Any

from app.config.settings import AppSettings, get_settings
from app.storage.memory_store import InMemoryAnalysisStore
from app.storage.postgis_store import PostGISStore, analysis_identifier
from app.storage.qdrant_store import QdrantEvidenceStore


class StorageService:
    def __init__(self, settings: AppSettings | None = None):
        self.settings = settings or get_settings()
        self.memory = InMemoryAnalysisStore()
        self._postgis: PostGISStore | None = None
        self._qdrant: QdrantEvidenceStore | None = None
        self._postgis_error: str | None = None
        self._qdrant_error: str | None = None

    def save_analysis(self, analysis: dict[str, Any]) -> dict[str, Any]:
        analysis.setdefault("run", {})
        analysis["run"].setdefault("analysis_id", analysis_identifier(analysis))
        self.memory.save(analysis)

        postgis = self.postgis
        if postgis:
            postgis.save_analysis_json(analysis)

        qdrant = self.qdrant
        if qdrant:
            qdrant.save_evidence(analysis)

        return analysis

    def get_by_asset_id(self, asset_id: str) -> dict[str, Any] | None:
        return self.memory.get(asset_id)

    def get_by_analysis_id(self, analysis_id: str) -> dict[str, Any] | None:
        postgis = self.postgis
        if postgis:
            return postgis.get_analysis(analysis_id)
        for analysis in self.memory.list():
            if analysis.get("run", {}).get("analysis_id") == analysis_id:
                return analysis
        return None

    def list_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        postgis = self.postgis
        if postgis:
            return postgis.list_runs(limit=limit)
        return [
            {
                "analysis_id": analysis.get("run", {}).get("analysis_id"),
                "asset_id": analysis["asset"]["asset_id"],
                "asset_name": analysis["asset"]["asset_name"],
                "analysis_mode": analysis["asset"].get("analysis_mode"),
                "risk_level": analysis["risk"]["level"],
                "risk_score": analysis["risk"]["score"],
                "created_at": analysis.get("run", {}).get("generated_at"),
            }
            for analysis in self.memory.list()[-limit:]
        ]

    def migrate(self) -> dict[str, Any]:
        postgis = self.postgis
        if not postgis:
            return {
                "migrated": False,
                "message": "PostGIS is not enabled or not available.",
                "status": self.status(),
            }
        postgis.migrate()
        return {"migrated": True, "message": "PostGIS schema is ready."}

    def search_evidence(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        qdrant = self.qdrant
        if not qdrant:
            return []
        return qdrant.search(query, limit=limit)

    def status(self) -> dict[str, Any]:
        postgis_status = {"enabled": self.settings.enable_postgis}
        if self.settings.enable_postgis:
            postgis_status.update(
                self.postgis.health()
                if self.postgis
                else {"available": False, "error": self._postgis_error}
            )

        qdrant_status = {"enabled": self.settings.enable_qdrant}
        if self.settings.enable_qdrant:
            qdrant_status.update(
                self.qdrant.health()
                if self.qdrant
                else {"available": False, "error": self._qdrant_error}
            )

        return {
            "mode": "production" if self.settings.enable_postgis or self.settings.enable_qdrant else "local",
            "memory": {"available": True, "items": len(self.memory.list())},
            "postgis": postgis_status,
            "qdrant": qdrant_status,
        }

    @property
    def postgis(self) -> PostGISStore | None:
        if not self.settings.enable_postgis:
            return None
        if self._postgis:
            return self._postgis
        try:
            self._postgis = PostGISStore(self.settings.postgis_dsn)
            self._postgis_error = None
        except Exception as exc:  # noqa: BLE001 - status should capture optional service failures.
            self._postgis_error = str(exc)
            if self.settings.strict_external_services:
                raise
        return self._postgis

    @property
    def qdrant(self) -> QdrantEvidenceStore | None:
        if not self.settings.enable_qdrant:
            return None
        if self._qdrant:
            return self._qdrant
        try:
            self._qdrant = QdrantEvidenceStore(
                url=self.settings.qdrant_url,
                collection_name=self.settings.qdrant_collection,
            )
            self._qdrant_error = None
        except Exception as exc:  # noqa: BLE001 - status should capture optional service failures.
            self._qdrant_error = str(exc)
            if self.settings.strict_external_services:
                raise
        return self._qdrant


storage_service = StorageService()
