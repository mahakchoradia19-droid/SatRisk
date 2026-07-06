from __future__ import annotations

import os
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Header, HTTPException

from app.auth.api_key import auth_status, check_api_key
from app.export.geojson_export import analysis_to_geojson, save_geojson_export
from app.export.geopackage_export import save_geopackage_export
from app.export.qgis_export import save_qgis_project
from app.models.analysis_models import demo_request_payload
from app.pipeline.analysis import run_asset_risk_analysis
from app.pipeline.live_analysis import run_live_sentinel1_analysis, run_live_sentinel2_analysis
from app.pipeline.live_satellite import LiveSatelliteProcessingError
from app.pipeline.live_satellite import describe_live_processing_requirements
from app.pipeline.metrics import compare_binary_masks, metrics_to_dict
from app.config.settings import get_settings
from app.jobs.manager import JobQueueFullError, job_manager, job_to_dict
from app.pipeline.scan_gate import ScanCapacityError
from app.qgis.pyqgis_bridge import pyqgis_status_dict
from app.satellite.planetary_computer import planetary_computer_status
from app.satellite.data_sources import data_source_summary
from app.satellite.copernicus_client import (
    CopernicusError,
    copernicus_stac_response,
    copernicus_status,
    download_copernicus_product,
    get_copernicus_access_token,
    search_copernicus_products,
    summarize_copernicus_products,
)
from app.satellite.scene_planner import make_scene_search_plan, scene_plan_to_dict
from app.satellite.stac_client import search_stac_items, summarize_stac_items
from app.storage.service import storage_service
from app.utils.geo import bbox_from_polygon
import numpy as np

router = APIRouter()


def _require_key(x_api_key: str | None) -> None:
    if not check_api_key(x_api_key):
        raise HTTPException(status_code=401, detail="Invalid or missing API key.")


@router.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "app": os.getenv("APP_NAME", "GeoRisk Copilot"),
        "auth": auth_status(),
    }


@router.get("/ready")
def ready() -> dict[str, Any]:
    storage = storage_service.status()
    external_errors = []
    for service_name in ("postgis", "qdrant"):
        service = storage.get(service_name, {})
        if service.get("enabled") and not service.get("available"):
            external_errors.append({"service": service_name, "error": service.get("error")})

    return {
        "ready": not external_errors,
        "storage": storage,
        "external_errors": external_errors,
    }


@router.get("/api/demo-request")
def demo_request() -> dict[str, Any]:
    return demo_request_payload()


@router.get("/api/data-sources")
def data_sources() -> list[dict[str, str]]:
    return data_source_summary()


@router.get("/api/live/requirements")
def live_requirements() -> dict[str, list[str]]:
    return describe_live_processing_requirements()


@router.get("/api/integrations/status")
def integrations_status() -> dict[str, Any]:
    return {
        "pyqgis": pyqgis_status_dict(),
        "planetary_computer": planetary_computer_status(),
        "copernicus": copernicus_status(),
        "storage": storage_service.status(),
    }


@router.get("/api/storage/status")
def storage_status() -> dict[str, Any]:
    return storage_service.status()


@router.post("/api/storage/migrate")
def storage_migrate(
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
) -> dict[str, Any]:
    _require_key(x_api_key)
    return storage_service.migrate()


@router.get("/api/copernicus/status")
def copernicus_status_endpoint() -> dict[str, Any]:
    return copernicus_status()


@router.post("/api/copernicus/token-check")
def copernicus_token_check(
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
) -> dict[str, Any]:
    _require_key(x_api_key)
    try:
        token = get_copernicus_access_token()
    except CopernicusError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"message": "Copernicus token request succeeded.", "token_preview": f"{token[:12]}..."}


@router.post("/api/copernicus/stac/search")
def copernicus_stac_search(
    payload: dict[str, Any],
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
) -> dict[str, Any]:
    _require_key(x_api_key)
    try:
        return copernicus_stac_response(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/copernicus/products/search")
def copernicus_products_search(
    payload: dict[str, Any],
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
) -> dict[str, Any]:
    _require_key(x_api_key)
    try:
        result = search_copernicus_products(
            bbox=payload.get("bbox"),
            aoi=payload.get("aoi"),
            date_start=payload.get("date_start", "2024-01-01T00:00:00.000Z"),
            date_end=payload.get("date_end", "2024-12-31T23:59:59.999Z"),
            collection_name=payload.get("collection_name", "SENTINEL-2"),
            limit=int(payload.get("limit", 10)),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "products": summarize_copernicus_products(result),
        "raw_count": len(result.get("value", [])),
        "error": result.get("error"),
        "url": result.get("url"),
    }


@router.post("/api/copernicus/products/download")
def copernicus_product_download(
    payload: dict[str, Any],
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
) -> dict[str, str]:
    _require_key(x_api_key)
    product_id = payload.get("product_id")
    if not product_id:
        raise HTTPException(status_code=400, detail="Send product_id.")
    try:
        path = download_copernicus_product(
            product_id=str(product_id),
            output_dir=payload.get("output_dir", "downloads/copernicus"),
        )
    except CopernicusError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"message": "Copernicus product downloaded.", "file_path": str(path)}


@router.post("/api/analyze")
def analyze(
    payload: dict[str, Any],
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
) -> dict[str, Any]:
    _require_key(x_api_key)
    try:
        analysis = run_asset_risk_analysis(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return storage_service.save_analysis(analysis)


@router.post("/api/analyze/live")
def analyze_live(
    payload: dict[str, Any],
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
) -> dict[str, Any]:
    _require_key(x_api_key)
    payload.setdefault("scan_wait_seconds", get_settings().inline_scan_wait_seconds)
    try:
        analysis = run_live_sentinel2_analysis(payload)
    except ScanCapacityError as exc:
        raise HTTPException(status_code=429, detail=str(exc), headers={"Retry-After": "30"}) from exc
    except (ValueError, LiveSatelliteProcessingError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return storage_service.save_analysis(analysis)


@router.post("/api/analyze/live-sar")
def analyze_live_sar(
    payload: dict[str, Any],
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
) -> dict[str, Any]:
    _require_key(x_api_key)
    payload.setdefault("scan_wait_seconds", get_settings().inline_scan_wait_seconds)
    try:
        analysis = run_live_sentinel1_analysis(payload)
    except ScanCapacityError as exc:
        raise HTTPException(status_code=429, detail=str(exc), headers={"Retry-After": "30"}) from exc
    except (ValueError, LiveSatelliteProcessingError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return storage_service.save_analysis(analysis)


@router.post("/api/jobs/analyze")
def submit_analysis_job(
    payload: dict[str, Any],
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
) -> dict[str, Any]:
    _require_key(x_api_key)
    analysis_type = payload.get("analysis_type", "demo")
    request_payload = payload.get("request") or payload
    analysis_func = _analysis_function(analysis_type)
    try:
        job = job_manager.submit(
            job_type=f"analysis:{analysis_type}",
            payload=request_payload,
            func=analysis_func,
            on_success=storage_service.save_analysis,
        )
    except JobQueueFullError as exc:
        raise HTTPException(status_code=429, detail=str(exc), headers={"Retry-After": "60"}) from exc
    return job_to_dict(job, include_result=False)


@router.get("/api/jobs")
def list_jobs() -> list[dict[str, Any]]:
    return [job_to_dict(job, include_result=False) for job in job_manager.list()]


@router.get("/api/jobs/{job_id}")
def get_job(job_id: str) -> dict[str, Any]:
    job = job_manager.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    return job_to_dict(job)


@router.post("/api/export/geojson")
def export_geojson(
    payload: dict[str, Any],
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
) -> dict[str, Any]:
    _require_key(x_api_key)
    analysis = run_asset_risk_analysis(payload)
    file_path = save_geojson_export(analysis)
    return {
        "message": "GeoJSON export created.",
        "file_path": str(file_path),
        "geojson": analysis_to_geojson(analysis),
    }


@router.post("/api/export/qgis")
def export_qgis(
    payload: dict[str, Any],
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
) -> dict[str, str]:
    _require_key(x_api_key)
    analysis = run_asset_risk_analysis(payload)
    paths = save_qgis_project(analysis)
    return {
        "message": "QGIS project export created.",
        "geojson_path": str(paths["geojson_path"]),
        "qgis_project_path": str(paths["qgis_project_path"]),
    }


@router.post("/api/export/geopackage")
def export_geopackage(
    payload: dict[str, Any],
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
) -> dict[str, str]:
    _require_key(x_api_key)
    analysis = run_asset_risk_analysis(payload)
    try:
        path = save_geopackage_export(analysis)
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "message": "GeoPackage export created.",
        "geopackage_path": str(path),
    }


@router.get("/api/analysis/{asset_id}")
def get_analysis(asset_id: str) -> dict[str, Any]:
    analysis = storage_service.get_by_asset_id(asset_id)
    if not analysis:
        raise HTTPException(status_code=404, detail="No analysis found for this asset.")
    return analysis


@router.get("/api/analysis-runs")
def list_analysis_runs(limit: int = 20) -> list[dict[str, Any]]:
    return storage_service.list_runs(limit=limit)


@router.get("/api/analysis-runs/{analysis_id}")
def get_analysis_run(analysis_id: str) -> dict[str, Any]:
    analysis = storage_service.get_by_analysis_id(analysis_id)
    if not analysis:
        raise HTTPException(status_code=404, detail="No analysis found for this analysis_id.")
    return analysis


@router.post("/api/evidence/search")
def evidence_search(
    payload: dict[str, Any],
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
) -> dict[str, Any]:
    _require_key(x_api_key)
    query = str(payload.get("query", "")).strip()
    if not query:
        raise HTTPException(status_code=400, detail="Send query.")
    return {
        "query": query,
        "results": storage_service.search_evidence(query=query, limit=int(payload.get("limit", 5))),
    }


@router.post("/api/evaluate")
def evaluate_masks(
    payload: dict[str, Any],
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
) -> dict[str, Any]:
    _require_key(x_api_key)
    try:
        predicted = np.array(payload["predicted_mask"], dtype=bool)
        reference = np.array(payload["reference_mask"], dtype=bool)
        metrics = compare_binary_masks(predicted, reference)
    except KeyError as exc:
        raise HTTPException(status_code=400, detail="Send predicted_mask and reference_mask.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "message": "Evaluation complete.",
        "metrics": metrics_to_dict(metrics),
    }


@router.post("/api/satellite/plan")
def satellite_plan(
    payload: dict[str, Any],
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
) -> dict[str, Any]:
    _require_key(x_api_key)
    if "aoi" not in payload:
        raise HTTPException(status_code=400, detail="Send an AOI polygon.")
    event_date = date.fromisoformat(payload.get("event_date", "2024-07-15"))
    plans = make_scene_search_plan(
        aoi=payload["aoi"],
        event_date=event_date,
        days_before=int(payload.get("days_before", 30)),
        days_after=int(payload.get("days_after", 10)),
        limit=int(payload.get("limit", 8)),
        sentinel2_cloud_cover_lte=float(payload.get("cloud_cover_lte", 80)),
    )
    return {
        "message": "Satellite scene plan created.",
        "plans": [scene_plan_to_dict(plan) for plan in plans],
    }


@router.post("/api/satellite/search")
def satellite_search(
    payload: dict[str, Any],
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
) -> dict[str, Any]:
    _require_key(x_api_key)

    if "bbox" in payload:
        bbox = payload["bbox"]
    elif "aoi" in payload:
        bbox = bbox_from_polygon(payload["aoi"])
    else:
        raise HTTPException(status_code=400, detail="Send either bbox or aoi.")

    result = search_stac_items(
        bbox=bbox,
        date_range=payload.get("date_range", "2024-01-01/2024-12-31"),
        collections=payload.get("collections"),
        limit=int(payload.get("limit", 5)),
        cloud_cover_lte=payload.get("cloud_cover_lte"),
        endpoint=payload.get("endpoint"),
        bearer_token=payload.get("bearer_token"),
    )

    return {
        "items": summarize_stac_items(result),
        "raw_count": len(result.get("features", [])),
        "error": result.get("error"),
        "request_body": result.get("request_body"),
        "endpoint": result.get("endpoint", payload.get("endpoint")),
    }


def _analysis_function(analysis_type: str):
    normalized = analysis_type.strip().lower()
    if normalized in {"demo", "local"}:
        return run_asset_risk_analysis
    if normalized in {"sentinel2", "sentinel-2", "live", "optical"}:
        return run_live_sentinel2_analysis
    if normalized in {"sentinel1", "sentinel-1", "sar", "live-sar", "radar"}:
        return run_live_sentinel1_analysis
    if normalized in {"deep", "deep-live"}:
        from app.pipeline.deep_analysis import run_deep_live_analysis

        return run_deep_live_analysis
    raise HTTPException(
        status_code=400,
        detail="analysis_type must be one of demo, sentinel2, sentinel1, or deep.",
    )
