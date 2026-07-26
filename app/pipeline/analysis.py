from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from app.analytics.geo_prior import flood_susceptibility
from app.models.analysis_models import AnalysisRequest, parse_analysis_request
from app.pipeline.demo_data import make_demo_rasters
from app.pipeline.raster_math import (
    classify_water,
    clean_binary_mask,
    keep_components_at_least,
    mask_ratio,
    mean_inside_mask,
)
from app.pipeline.risk import calculate_risk_score
from app.pipeline.vectorize import mask_to_features
from app.rag.simple_rag import explain_risk
from app.utils.geo import centroid_from_polygon, feature_collection, validate_polygon


def run_asset_risk_analysis(payload: dict[str, Any] | AnalysisRequest) -> dict[str, Any]:
    request = payload if isinstance(payload, AnalysisRequest) else parse_analysis_request(payload)
    validate_polygon(request.aoi)

    if request.analysis_mode != "demo":
        raise ValueError(
            "Live raster processing is not enabled yet. Use analysis_mode='demo' for the working "
            "foundation, or use /api/satellite/search to discover live scenes first."
        )

    lon, lat = centroid_from_polygon(request.aoi)
    geo = flood_susceptibility(lat, lon)
    rasters = make_demo_rasters(request.aoi, susceptibility=float(geo["susceptibility"]))
    before_water = classify_water(rasters.before_water_index, request.parameters.water_threshold)
    after_water = classify_water(rasters.after_water_index, request.parameters.water_threshold)
    current_water = keep_components_at_least(
        clean_binary_mask(after_water),
        request.parameters.minimum_flood_cells,
    )
    new_water = keep_components_at_least(
        clean_binary_mask(after_water & ~before_water),
        request.parameters.minimum_flood_cells,
    )

    low_elevation_zone = rasters.elevation_risk >= 0.60
    before_built_up = rasters.before_built_up_index >= request.parameters.built_up_threshold
    built_up_zone = rasters.after_built_up_index >= request.parameters.built_up_threshold
    built_up_expansion = keep_components_at_least(
        clean_binary_mask(built_up_zone & ~before_built_up),
        request.parameters.minimum_change_cells,
    )
    vegetation_drop = rasters.before_vegetation_index - rasters.after_vegetation_index
    vegetation_stress = keep_components_at_least(
        clean_binary_mask(
            (vegetation_drop >= request.parameters.vegetation_drop_threshold)
            & (rasters.before_vegetation_index >= 0.35)
        ),
        request.parameters.minimum_change_cells,
    )
    road_risk_zone = rasters.road_access_risk >= 0.62
    rainfall_hotspot = rasters.rainfall_anomaly >= 0.55

    exposed_new_water = new_water
    asset_exposure_zone = keep_components_at_least(
        clean_binary_mask(
            (new_water & (low_elevation_zone | built_up_zone | road_risk_zone))
            | (built_up_expansion & low_elevation_zone)
            | (vegetation_stress & rainfall_hotspot)
        ),
        request.parameters.minimum_flood_cells,
    )

    current_water_features = mask_to_features(
        current_water,
        rasters.bbox,
        label="current-water-extent",
        min_cells=request.parameters.minimum_flood_cells,
    )
    flood_features = mask_to_features(
        exposed_new_water,
        rasters.bbox,
        label="new-flood-water",
        min_cells=request.parameters.minimum_flood_cells,
    )
    built_up_features = mask_to_features(
        built_up_expansion,
        rasters.bbox,
        label="built-up-expansion",
        min_cells=request.parameters.minimum_change_cells,
    )
    vegetation_features = mask_to_features(
        vegetation_stress,
        rasters.bbox,
        label="vegetation-stress",
        min_cells=request.parameters.minimum_change_cells,
    )
    exposure_features = mask_to_features(
        asset_exposure_zone,
        rasters.bbox,
        label="asset-exposure-zone",
        min_cells=request.parameters.minimum_flood_cells,
    )

    metrics = {
        "current_water_ratio": mask_ratio(current_water),
        "new_water_ratio": mask_ratio(new_water),
        "low_elevation_overlap": mask_ratio(new_water & low_elevation_zone),
        "built_up_overlap": mask_ratio(new_water & built_up_zone),
        "road_exposure": mask_ratio(new_water & road_risk_zone),
        "built_up_expansion_ratio": mask_ratio(built_up_expansion),
        "vegetation_stress_ratio": mask_ratio(vegetation_stress),
        "asset_exposure_ratio": mask_ratio(asset_exposure_zone),
        "rainfall_hotspot_ratio": mask_ratio(rainfall_hotspot),
        "mean_elevation_risk_in_flood": mean_inside_mask(rasters.elevation_risk, new_water),
        "mean_built_up_in_flood": mean_inside_mask(rasters.after_built_up_index, new_water),
        "mean_rainfall_anomaly_in_flood": mean_inside_mask(rasters.rainfall_anomaly, new_water),
    }

    risk = calculate_risk_score(metrics, request.parameters.risk_sensitivity)
    explanation = explain_risk(
        asset_name=request.asset_name,
        risk_level=risk.level,
        risk_score=risk.score,
        metrics=metrics,
        reasons=risk.main_reasons,
    )

    return {
        "asset": {
            "asset_id": request.asset_id,
            "asset_name": request.asset_name,
            "analysis_mode": request.analysis_mode,
            "latitude": round(lat, 5),
            "longitude": round(lon, 5),
        },
        "geo_context": {
            "flood_susceptibility": geo["susceptibility"],
            "susceptibility_band": geo["band"],
            "nearest_region": geo["nearest_region"],
            "dominant_driver": geo["dominant_driver"],
        },
        "run": {
            "generated_at": datetime.now(UTC).isoformat(),
            "source": "deterministic demo raster",
            "note": (
                "This run uses synthetic satellite-like raster layers so the pipeline can be tested "
                "without external credentials. The same output shape is used for live imagery later."
            ),
        },
        "parameters": {
            "water_threshold": request.parameters.water_threshold,
            "built_up_threshold": request.parameters.built_up_threshold,
            "vegetation_drop_threshold": request.parameters.vegetation_drop_threshold,
            "minimum_flood_cells": request.parameters.minimum_flood_cells,
            "minimum_change_cells": request.parameters.minimum_change_cells,
            "risk_sensitivity": request.parameters.risk_sensitivity,
        },
        "risk": {
            "score": risk.score,
            "level": risk.level,
            "main_reasons": risk.main_reasons,
            "coverage": risk.coverage,
            "unmeasured": list(risk.unmeasured),
        },
        "decision": _decision_report(risk.level, risk.score, metrics),
        "metrics": metrics,
        "layers": {
            "current_water_extent": feature_collection(current_water_features),
            "new_flood_water": feature_collection(flood_features),
            "built_up_expansion": feature_collection(built_up_features),
            "vegetation_stress": feature_collection(vegetation_features),
            "asset_exposure_zones": feature_collection(exposure_features),
        },
        "explanation": explanation,
    }


def _decision_report(risk_level: str, risk_score: int, metrics: dict[str, float]) -> dict[str, Any]:
    if risk_score >= 75:
        action = "send_to_field_validation"
    elif risk_score >= 55:
        action = "manual_underwriting_review"
    elif risk_score >= 35:
        action = "approve_with_monitoring"
    else:
        action = "standard_review"

    watch_items: list[str] = []
    if metrics.get("new_water_ratio", 0) > 0.08:
        watch_items.append("new flood water near the asset")
    if metrics.get("built_up_expansion_ratio", 0) > 0.03:
        watch_items.append("recent built-up expansion")
    if metrics.get("vegetation_stress_ratio", 0) > 0.04:
        watch_items.append("vegetation stress after the event window")
    if metrics.get("road_exposure", 0) > 0.05:
        watch_items.append("road access exposure")

    confidence = min(
        0.95,
        0.58
        + metrics.get("new_water_ratio", 0) * 1.2
        + metrics.get("asset_exposure_ratio", 0) * 1.1
        + metrics.get("rainfall_hotspot_ratio", 0) * 0.4,
    )

    return {
        "recommended_action": action,
        "risk_level": risk_level,
        "confidence": round(confidence, 2),
        "watch_items": watch_items or ["no major satellite-derived warning in this run"],
        "business_context": [
            "insurance underwriting",
            "secured lending checks",
            "logistics continuity planning",
            "disaster response triage",
        ],
    }
