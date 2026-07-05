from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def analysis_to_geojson(analysis: dict[str, Any]) -> dict[str, Any]:
    features = []

    for layer_name, layer in analysis.get("layers", {}).items():
        for feature in layer.get("features", []):
            enriched = {
                **feature,
                "properties": {
                    **feature.get("properties", {}),
                    "layer_name": layer_name,
                    "asset_id": analysis["asset"]["asset_id"],
                    "asset_name": analysis["asset"]["asset_name"],
                    "risk_score": analysis["risk"]["score"],
                    "risk_level": analysis["risk"]["level"],
                    "generated_at": analysis["run"]["generated_at"],
                },
            }
            features.append(enriched)

    return {
        "type": "FeatureCollection",
        "name": f"{analysis['asset']['asset_id']}_georisk_layers",
        "metadata": {
            "asset": analysis["asset"],
            "risk": analysis["risk"],
            "metrics": analysis["metrics"],
            "layer_names": list(analysis.get("layers", {}).keys()),
        },
        "features": features,
    }


def export_file_name(asset_id: str, suffix: str = "georisk_vectors") -> str:
    safe_asset_id = "".join(char if char.isalnum() or char in {"-", "_"} else "-" for char in asset_id)
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    return f"{safe_asset_id}_{suffix}_{timestamp}.geojson"


def save_geojson_export(analysis: dict[str, Any], output_dir: str | Path = "exports") -> Path:
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    file_path = output_path / export_file_name(analysis["asset"]["asset_id"])
    file_path.write_text(json.dumps(analysis_to_geojson(analysis), indent=2), encoding="utf-8")
    return file_path
