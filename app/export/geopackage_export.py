from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.export.geojson_export import analysis_to_geojson


def save_geopackage_export(analysis: dict[str, Any], output_dir: str | Path = "exports") -> Path:
    try:
        import geopandas as gpd
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "geopandas is not installed. Install the geo extras before exporting GeoPackage files."
        ) from exc

    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    file_path = output_path / geopackage_file_name(analysis["asset"]["asset_id"])

    geojson = analysis_to_geojson(analysis)
    if geojson["features"]:
        frame = gpd.GeoDataFrame.from_features(geojson["features"], crs="EPSG:4326")
    else:
        frame = gpd.GeoDataFrame(geometry=gpd.GeoSeries([], crs="EPSG:4326"))
    frame.to_file(file_path, layer="georisk_layers", driver="GPKG")
    return file_path


def geopackage_file_name(asset_id: str) -> str:
    safe_asset_id = "".join(char if char.isalnum() or char in {"-", "_"} else "-" for char in asset_id)
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    return f"{safe_asset_id}_georisk_layers_{timestamp}.gpkg"
