from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any


class PostGISStore:
    def __init__(self, dsn: str):
        try:
            import psycopg
        except ModuleNotFoundError as exc:
            raise RuntimeError(
                "psycopg is not installed. Install the storage extras before using PostGIS."
            ) from exc

        self._psycopg = psycopg
        self._dsn = dsn

    def migrate(self) -> None:
        schema_path = Path(__file__).with_name("schema.sql")
        with self._psycopg.connect(self._dsn) as connection:
            with connection.cursor() as cursor:
                cursor.execute(schema_path.read_text(encoding="utf-8"))

    def health(self) -> dict[str, Any]:
        try:
            with self._psycopg.connect(self._dsn, connect_timeout=3) as connection:
                with connection.cursor() as cursor:
                    cursor.execute("select postgis_version();")
                    version = cursor.fetchone()[0]
            return {"available": True, "postgis_version": version}
        except Exception as exc:  # noqa: BLE001 - status endpoint should report connection failures.
            return {"available": False, "error": str(exc)}

    def save_analysis_json(self, analysis: dict[str, Any]) -> None:
        analysis_id = analysis_identifier(analysis)
        sql = """
        insert into analysis_runs (
            analysis_id, asset_id, asset_name, analysis_mode, risk_level, risk_score, payload
        )
        values (%s, %s, %s, %s, %s, %s, %s)
        on conflict (analysis_id)
        do update set
            asset_id = excluded.asset_id,
            asset_name = excluded.asset_name,
            analysis_mode = excluded.analysis_mode,
            risk_level = excluded.risk_level,
            risk_score = excluded.risk_score,
            payload = excluded.payload,
            updated_at = now();
        """
        with self._psycopg.connect(self._dsn) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    sql,
                    (
                        analysis_id,
                        analysis["asset"]["asset_id"],
                        analysis["asset"]["asset_name"],
                        analysis["asset"].get("analysis_mode", "unknown"),
                        analysis["risk"]["level"],
                        analysis["risk"]["score"],
                        self._psycopg.types.json.Jsonb(analysis),
                    ),
                )
                self._save_features(cursor, analysis_id, analysis)

    def get_analysis(self, analysis_id: str) -> dict[str, Any] | None:
        with self._psycopg.connect(self._dsn) as connection:
            with connection.cursor() as cursor:
                cursor.execute("select payload from analysis_runs where analysis_id = %s", (analysis_id,))
                row = cursor.fetchone()
                return row[0] if row else None

    def list_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._psycopg.connect(self._dsn) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    select analysis_id, asset_id, asset_name, analysis_mode, risk_level, risk_score, created_at
                    from analysis_runs
                    order by created_at desc
                    limit %s
                    """,
                    (limit,),
                )
                rows = cursor.fetchall()
        return [
            {
                "analysis_id": row[0],
                "asset_id": row[1],
                "asset_name": row[2],
                "analysis_mode": row[3],
                "risk_level": row[4],
                "risk_score": row[5],
                "created_at": row[6].isoformat() if row[6] else None,
            }
            for row in rows
        ]

    def _save_features(self, cursor: Any, analysis_id: str, analysis: dict[str, Any]) -> None:
        cursor.execute("delete from flood_features where analysis_id = %s", (analysis_id,))
        for layer_name, layer in analysis.get("layers", {}).items():
            for index, feature in enumerate(layer.get("features", []), start=1):
                geometry = feature.get("geometry")
                if not geometry:
                    continue
                properties = {
                    **feature.get("properties", {}),
                    "layer_name": layer_name,
                }
                feature_id = f"{analysis_id}:{properties.get('id') or f'{layer_name}-{index}'}"
                cursor.execute(
                    """
                    insert into flood_features (
                        feature_id, analysis_id, asset_id, label, properties, geometry
                    )
                    values (%s, %s, %s, %s, %s, st_setsrid(st_geomfromgeojson(%s), 4326))
                    on conflict (feature_id)
                    do update set
                        properties = excluded.properties,
                        geometry = excluded.geometry
                    """,
                    (
                        feature_id,
                        analysis_id,
                        analysis["asset"]["asset_id"],
                        properties.get("label", layer_name),
                        self._psycopg.types.json.Jsonb(properties),
                        json.dumps(geometry),
                    ),
                )


def analysis_identifier(analysis: dict[str, Any]) -> str:
    existing = analysis.get("run", {}).get("analysis_id")
    if existing:
        return str(existing)
    asset_id = analysis.get("asset", {}).get("asset_id", "asset")
    generated_at = analysis.get("run", {}).get("generated_at")
    if generated_at:
        return f"{asset_id}-{generated_at}".replace(":", "").replace("+", "Z")
    return f"{asset_id}-{uuid.uuid4().hex[:12]}"
