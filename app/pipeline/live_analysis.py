from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

import numpy as np

from app.pipeline.live_satellite import (
    LiveSatelliteProcessingError,
    build_ndwi_window_from_stac_item,
    build_sar_water_window_from_stac_item,
)
from app.pipeline.raster_math import (
    classify_water,
    clean_binary_mask,
    keep_components_at_least,
    mask_ratio,
)
from app.pipeline.raster_vectorize import mask_to_geojson_features_with_rasterio
from app.config.settings import get_settings
from app.pipeline.risk import calculate_risk_score
from app.pipeline.scan_gate import scan_gate
from app.rag.simple_rag import explain_risk
from app.satellite.scene_planner import choose_lowest_cloud_scene, make_scene_search_plan
from app.satellite.stac_client import search_stac_items
from app.satellite.planetary_computer import sign_stac_item_if_possible
from app.utils.geo import feature_collection, validate_polygon


def run_live_sentinel2_analysis(payload: dict[str, Any]) -> dict[str, Any]:
    wait = payload.get("scan_wait_seconds")
    with scan_gate.slot(None if wait is None else float(wait)):
        return _run_live_sentinel2(payload)


def _run_live_sentinel2(payload: dict[str, Any]) -> dict[str, Any]:
    aoi = validate_polygon(payload["aoi"])
    asset_id = str(payload.get("asset_id") or "live-sentinel2-asset")
    asset_name = str(payload.get("asset_name") or "Live Sentinel-2 Asset")
    event_date = date.fromisoformat(payload.get("event_date", "2024-07-15"))
    water_threshold = float(payload.get("water_threshold", 0.2))
    max_size = min(int(payload.get("max_size", 512)), get_settings().raster_window_max_size)

    plans = make_scene_search_plan(
        aoi=aoi,
        event_date=event_date,
        days_before=int(payload.get("days_before", 30)),
        days_after=int(payload.get("days_after", 10)),
        limit=int(payload.get("limit", 8)),
        sentinel2_cloud_cover_lte=float(payload.get("cloud_cover_lte", 80)),
    )

    before_plan = next(plan for plan in plans if plan.name == "before_sentinel_2")
    after_plan = next(plan for plan in plans if plan.name == "after_sentinel_2")

    before_item = _search_best_item(before_plan.request_body, payload.get("endpoint"))
    after_item = _search_best_item(after_plan.request_body, payload.get("endpoint"))

    if before_item is None or after_item is None:
        raise LiveSatelliteProcessingError(
            "Could not find usable before/after Sentinel-2 scenes for this AOI and event date."
        )

    before_item = sign_stac_item_if_possible(before_item)
    after_item = sign_stac_item_if_possible(after_item)

    before_ndwi = build_ndwi_window_from_stac_item(before_item, aoi=aoi, max_size=max_size)
    after_ndwi = build_ndwi_window_from_stac_item(after_item, aoi=aoi, max_size=max_size)

    rows = min(before_ndwi.water_index.shape[0], after_ndwi.water_index.shape[0])
    cols = min(before_ndwi.water_index.shape[1], after_ndwi.water_index.shape[1])
    before_index = _replace_nan(before_ndwi.water_index[:rows, :cols])
    after_index = _replace_nan(after_ndwi.water_index[:rows, :cols])

    before_water = classify_water(before_index, water_threshold)
    after_water = classify_water(after_index, water_threshold)
    minimum_flood_pixels = int(payload.get("minimum_flood_pixels", 8))
    new_water = keep_components_at_least(
        clean_binary_mask(after_water & ~before_water),
        minimum_flood_pixels,
    )

    if after_ndwi.transform is None or after_ndwi.crs is None:
        raise LiveSatelliteProcessingError("Live raster transform/CRS metadata is missing.")

    flood_features = mask_to_geojson_features_with_rasterio(
        new_water,
        transform=after_ndwi.transform,
        src_crs=after_ndwi.crs,
        min_area_pixels=minimum_flood_pixels,
    )

    # NDWI gives us water and nothing else. Terrain, built-up and road exposure
    # need the DEM and land-cover rasters that only the deep pipeline loads, so
    # leave them out instead of reporting them as zero - calculate_risk_score
    # scores against whatever is present and reports the coverage it had.
    metrics = {
        "current_water_ratio": mask_ratio(after_water),
        "new_water_ratio": mask_ratio(new_water),
    }
    risk = calculate_risk_score(metrics, payload.get("risk_sensitivity", "balanced"))
    explanation = explain_risk(
        asset_name=asset_name,
        risk_level=risk.level,
        risk_score=risk.score,
        metrics=metrics,
        reasons=risk.main_reasons,
    )

    return {
        "asset": {
            "asset_id": asset_id,
            "asset_name": asset_name,
            "analysis_mode": "live-sentinel-2",
        },
        "run": {
            "generated_at": datetime.now(UTC).isoformat(),
            "source": "open STAC Sentinel-2 assets",
            "event_date": event_date.isoformat(),
            "note": (
                "This run reads real Sentinel-2 green/NIR assets with rasterio, computes NDWI, "
                "detects new water, and polygonizes the mask."
            ),
        },
        "satellite": {
            "before_scene": _scene_summary(before_item),
            "after_scene": _scene_summary(after_item),
            "water_index": "NDWI",
            "water_threshold": water_threshold,
        },
        "risk": {
            "score": risk.score,
            "level": risk.level,
            "main_reasons": risk.main_reasons,
            "coverage": risk.coverage,
            "unmeasured": list(risk.unmeasured),
        },
        "metrics": metrics,
        "layers": {
            "new_flood_water": feature_collection(flood_features),
        },
        "explanation": explanation,
    }


def run_live_sentinel1_analysis(payload: dict[str, Any]) -> dict[str, Any]:
    wait = payload.get("scan_wait_seconds")
    with scan_gate.slot(None if wait is None else float(wait)):
        return _run_live_sentinel1(payload)


def _run_live_sentinel1(payload: dict[str, Any]) -> dict[str, Any]:
    aoi = validate_polygon(payload["aoi"])
    asset_id = str(payload.get("asset_id") or "live-sentinel1-asset")
    asset_name = str(payload.get("asset_name") or "Live Sentinel-1 Asset")
    event_date = date.fromisoformat(payload.get("event_date", "2024-07-15"))
    backscatter_threshold_db = float(payload.get("backscatter_threshold_db", -14.0))
    max_size = min(int(payload.get("max_size", 512)), get_settings().raster_window_max_size)
    polarization = str(payload.get("polarization", "vv")).lower()

    plans = make_scene_search_plan(
        aoi=aoi,
        event_date=event_date,
        days_before=int(payload.get("days_before", 30)),
        days_after=int(payload.get("days_after", 15)),
        limit=int(payload.get("limit", 8)),
    )

    before_plan = next(plan for plan in plans if plan.name == "before_sentinel_1")
    after_plan = next(plan for plan in plans if plan.name == "after_sentinel_1")

    before_item = _search_temporal_item(before_plan.request_body, payload.get("endpoint"), pick="latest")
    after_item = _search_temporal_item(after_plan.request_body, payload.get("endpoint"), pick="earliest")

    if before_item is None or after_item is None:
        raise LiveSatelliteProcessingError(
            "Could not find usable before/after Sentinel-1 scenes for this AOI and event date."
        )

    before_item = sign_stac_item_if_possible(before_item)
    after_item = sign_stac_item_if_possible(after_item)

    before_sar = build_sar_water_window_from_stac_item(
        before_item,
        aoi=aoi,
        polarization=polarization,
        max_size=max_size,
    )
    after_sar = build_sar_water_window_from_stac_item(
        after_item,
        aoi=aoi,
        polarization=polarization,
        max_size=max_size,
    )

    rows = min(before_sar.values.shape[0], after_sar.values.shape[0])
    cols = min(before_sar.values.shape[1], after_sar.values.shape[1])
    before_db = _replace_nan(before_sar.values[:rows, :cols])
    after_db = _replace_nan(after_sar.values[:rows, :cols])

    before_water = before_db <= backscatter_threshold_db
    after_water = after_db <= backscatter_threshold_db
    minimum_flood_pixels = int(payload.get("minimum_flood_pixels", 8))
    new_water = keep_components_at_least(
        clean_binary_mask(after_water & ~before_water),
        minimum_flood_pixels,
    )

    flood_features = mask_to_geojson_features_with_rasterio(
        new_water,
        transform=after_sar.transform,
        src_crs=after_sar.crs,
        min_area_pixels=minimum_flood_pixels,
    )

    # Same limitation as the optical path: SAR backscatter separates water from
    # land, but says nothing about elevation or what is built on the ground.
    metrics = {
        "current_water_ratio": mask_ratio(after_water),
        "new_water_ratio": mask_ratio(new_water),
    }
    risk = calculate_risk_score(metrics, payload.get("risk_sensitivity", "balanced"))
    explanation = explain_risk(
        asset_name=asset_name,
        risk_level=risk.level,
        risk_score=risk.score,
        metrics=metrics,
        reasons=risk.main_reasons,
    )

    return {
        "asset": {
            "asset_id": asset_id,
            "asset_name": asset_name,
            "analysis_mode": "live-sentinel-1",
        },
        "run": {
            "generated_at": datetime.now(UTC).isoformat(),
            "source": "open STAC Sentinel-1 RTC assets",
            "event_date": event_date.isoformat(),
            "note": (
                "This run reads real Sentinel-1 RTC SAR assets with rasterio, thresholds low "
                "backscatter as water, detects new water, and polygonizes the mask."
            ),
        },
        "satellite": {
            "before_scene": _scene_summary(before_item),
            "after_scene": _scene_summary(after_item),
            "water_signal": f"{polarization.upper()} backscatter dB",
            "backscatter_threshold_db": backscatter_threshold_db,
        },
        "risk": {
            "score": risk.score,
            "level": risk.level,
            "main_reasons": risk.main_reasons,
            "coverage": risk.coverage,
            "unmeasured": list(risk.unmeasured),
        },
        "metrics": metrics,
        "layers": {
            "new_flood_water": feature_collection(flood_features),
        },
        "explanation": explanation,
    }


def _search_best_item(request_body: dict[str, Any], endpoint: str | None) -> dict[str, Any] | None:
    result = search_stac_items(
        bbox=request_body["bbox"],
        date_range=request_body["datetime"],
        collections=request_body["collections"],
        limit=request_body.get("limit", 8),
        cloud_cover_lte=request_body.get("query", {}).get("eo:cloud_cover", {}).get("lte"),
        endpoint=endpoint,
    )
    return choose_lowest_cloud_scene(result.get("features", []))


def _search_temporal_item(
    request_body: dict[str, Any],
    endpoint: str | None,
    pick: str,
) -> dict[str, Any] | None:
    result = search_stac_items(
        bbox=request_body["bbox"],
        date_range=request_body["datetime"],
        collections=request_body["collections"],
        limit=request_body.get("limit", 8),
        endpoint=endpoint,
    )
    items = result.get("features", [])
    if not items:
        return None

    reverse = pick == "latest"
    return sorted(items, key=lambda item: item.get("properties", {}).get("datetime", ""), reverse=reverse)[0]


def _replace_nan(values: np.ndarray) -> np.ndarray:
    finite = values[np.isfinite(values)]
    fill_value = float(finite.min()) if finite.size else -1.0
    return np.nan_to_num(values, nan=fill_value)


def _scene_summary(item: dict[str, Any]) -> dict[str, Any]:
    properties = item.get("properties", {})
    return {
        "id": item.get("id"),
        "collection": item.get("collection"),
        "datetime": properties.get("datetime"),
        "cloud_cover": properties.get("eo:cloud_cover"),
        "asset_keys": sorted(item.get("assets", {}).keys()),
    }
