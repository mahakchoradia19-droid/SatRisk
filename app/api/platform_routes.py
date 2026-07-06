from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Header, HTTPException

from app.auth.api_key import check_api_key, expected_api_key
from app.config.settings import get_settings
from app.jobs.manager import JobQueueFullError, job_manager, job_to_dict
from app.pipeline.scan_gate import ScanCapacityError, scan_gate
from app.monitoring.alerts import alert_store
from app.monitoring.scheduler import monitoring_scheduler
from app.pipeline.analysis import run_asset_risk_analysis
from app.pipeline.deep_analysis import run_deep_live_analysis
from app.pipeline.live_satellite import LiveSatelliteProcessingError
from app.portfolio.models import (
    PortfolioValidationError,
    new_portfolio,
    parse_portfolio_csv,
    parse_portfolio_geojson,
)
from app.portfolio.service import run_portfolio_analysis
from app.portfolio.store import portfolio_store
from app.reports.html_report import (
    build_asset_report_html,
    build_portfolio_report_html,
    save_report_html,
    save_report_text,
)
from app.reports.narrative import build_narrative_report
from app.reports.pdf_report import pdf_support_status, save_asset_report_pdf, save_portfolio_report_pdf
from app.storage.service import storage_service
from app.tenants.metering import QuotaExceededError, RateLimitExceededError, usage_meter
from app.tenants.registry import PLANS, TenantError, tenant_registry

platform_router = APIRouter()

ApiKeyHeader = Annotated[str | None, Header(alias="X-API-Key")]

ADMIN_ORG = {"org_id": "admin", "name": "admin", "plan": "enterprise", "limits": PLANS["enterprise"]}
DEFAULT_ORG = {"org_id": "default", "name": "default", "plan": "enterprise", "limits": PLANS["enterprise"]}


def _is_admin(x_api_key: str | None) -> bool:
    admin_key = expected_api_key()
    return admin_key is not None and x_api_key == admin_key


def _require_admin(x_api_key: str | None) -> None:
    """Admin endpoints use the bootstrap API_KEY. Without one set, local mode is open."""
    if expected_api_key() is None and not tenant_registry.has_orgs():
        return
    if not _is_admin(x_api_key):
        raise HTTPException(status_code=401, detail="Admin API key required.")


def _resolve_org(x_api_key: str | None, endpoint: str) -> dict[str, Any]:
    """Resolve the calling organization, meter the call, and enforce plan limits.

    Backward compatible: until the first org is created, the legacy single
    API_KEY behavior applies and calls are not metered.
    """
    if not tenant_registry.has_orgs():
        if not check_api_key(x_api_key):
            raise HTTPException(status_code=401, detail="Invalid or missing API key.")
        return DEFAULT_ORG

    if _is_admin(x_api_key):
        return ADMIN_ORG

    org = tenant_registry.resolve_key(x_api_key)
    if not org:
        raise HTTPException(status_code=401, detail="Invalid or missing API key.")

    limits = org["limits"]
    try:
        usage_meter.record(
            org_id=org["org_id"],
            endpoint=endpoint,
            monthly_quota=limits["monthly_call_quota"],
            rate_per_minute=limits["rate_per_minute"],
        )
    except RateLimitExceededError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except QuotaExceededError as exc:
        raise HTTPException(status_code=402, detail=str(exc)) from exc
    return org


def _get_org_portfolio(portfolio_id: str, org: dict[str, Any]):
    portfolio = portfolio_store.get(portfolio_id)
    if not portfolio:
        raise HTTPException(status_code=404, detail="Portfolio not found.")
    if org["org_id"] not in {"admin", "default"} and portfolio.org_id != org["org_id"]:
        raise HTTPException(status_code=404, detail="Portfolio not found.")
    return portfolio


# ---------------------------------------------------------------- portfolios


@platform_router.post("/api/portfolios")
def create_portfolio(payload: dict[str, Any], x_api_key: ApiKeyHeader = None) -> dict[str, Any]:
    """Create a portfolio from inline assets, a CSV string, or a GeoJSON FeatureCollection."""
    org = _resolve_org(x_api_key, "portfolios.create")
    name = str(payload.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Send a portfolio name.")

    try:
        if payload.get("csv"):
            assets = parse_portfolio_csv(str(payload["csv"]))
        elif payload.get("geojson"):
            assets = parse_portfolio_geojson(payload["geojson"])
        else:
            raise PortfolioValidationError(
                "Send assets as 'csv' (string with columns asset_id, asset_name, latitude, longitude"
                "[, buffer_km, value, category]) or 'geojson' (FeatureCollection of Points/Polygons)."
            )
    except PortfolioValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    max_assets = org["limits"]["max_portfolio_assets"]
    if len(assets) > max_assets:
        raise HTTPException(
            status_code=400,
            detail=f"Portfolio has {len(assets)} assets; the {org['plan']} plan allows {max_assets}.",
        )

    portfolio = new_portfolio(
        name=name,
        org_id=org["org_id"],
        assets=assets,
        analysis_mode=str(payload.get("analysis_mode", "demo")),
    )
    portfolio_store.save(portfolio)
    return portfolio.to_dict(include_assets=False)


@platform_router.get("/api/portfolios")
def list_portfolios(x_api_key: ApiKeyHeader = None) -> list[dict[str, Any]]:
    org = _resolve_org(x_api_key, "portfolios.list")
    org_filter = None if org["org_id"] in {"admin", "default"} else org["org_id"]
    return [portfolio.to_dict(include_assets=False) for portfolio in portfolio_store.list(org_filter)]


@platform_router.get("/api/portfolios/{portfolio_id}")
def get_portfolio(portfolio_id: str, x_api_key: ApiKeyHeader = None) -> dict[str, Any]:
    org = _resolve_org(x_api_key, "portfolios.get")
    return _get_org_portfolio(portfolio_id, org).to_dict()


@platform_router.delete("/api/portfolios/{portfolio_id}")
def delete_portfolio(portfolio_id: str, x_api_key: ApiKeyHeader = None) -> dict[str, Any]:
    org = _resolve_org(x_api_key, "portfolios.delete")
    _get_org_portfolio(portfolio_id, org)
    portfolio_store.delete(portfolio_id)
    return {"deleted": True, "portfolio_id": portfolio_id}


@platform_router.post("/api/portfolios/{portfolio_id}/analyze")
def analyze_portfolio(
    portfolio_id: str,
    payload: dict[str, Any] | None = None,
    x_api_key: ApiKeyHeader = None,
) -> dict[str, Any]:
    """Run batch risk analysis across the whole portfolio, inline or as a background job."""
    org = _resolve_org(x_api_key, "portfolios.analyze")
    portfolio = _get_org_portfolio(portfolio_id, org)
    background = bool((payload or {}).get("background", len(portfolio.assets) > 100))
    if background:
        try:
            job = job_manager.submit(
                job_type="portfolio:analyze",
                payload={
                    "portfolio_id": portfolio.portfolio_id,
                    "asset_id": portfolio.portfolio_id,
                    "asset_name": portfolio.name,
                },
                func=lambda _payload: run_portfolio_analysis(portfolio),
            )
        except JobQueueFullError as exc:
            raise HTTPException(status_code=429, detail=str(exc), headers={"Retry-After": "60"}) from exc
        return job_to_dict(job, include_result=False)
    return run_portfolio_analysis(portfolio)


@platform_router.get("/api/portfolios/{portfolio_id}/snapshot")
def portfolio_snapshot(portfolio_id: str, x_api_key: ApiKeyHeader = None) -> dict[str, Any]:
    org = _resolve_org(x_api_key, "portfolios.snapshot")
    _get_org_portfolio(portfolio_id, org)
    snapshot = portfolio_store.latest_snapshot(portfolio_id)
    if not snapshot:
        raise HTTPException(status_code=404, detail="No analysis snapshot yet. Run /analyze first.")
    return snapshot


@platform_router.get("/api/portfolios/{portfolio_id}/history")
def portfolio_history(portfolio_id: str, x_api_key: ApiKeyHeader = None) -> list[dict[str, Any]]:
    org = _resolve_org(x_api_key, "portfolios.history")
    _get_org_portfolio(portfolio_id, org)
    return portfolio_store.snapshot_history(portfolio_id)


# ---------------------------------------------------------------- monitoring


@platform_router.post("/api/portfolios/{portfolio_id}/monitoring")
def set_monitoring(
    portfolio_id: str,
    payload: dict[str, Any],
    x_api_key: ApiKeyHeader = None,
) -> dict[str, Any]:
    org = _resolve_org(x_api_key, "monitoring.set")
    portfolio = _get_org_portfolio(portfolio_id, org)
    portfolio.monitoring_enabled = bool(payload.get("enabled", True))
    portfolio_store.save(portfolio)
    if portfolio.monitoring_enabled:
        monitoring_scheduler.start()
    return portfolio.to_dict(include_assets=False)


@platform_router.post("/api/portfolios/{portfolio_id}/scan")
def scan_portfolio(portfolio_id: str, x_api_key: ApiKeyHeader = None) -> dict[str, Any]:
    """Scan now: re-analyze, diff against the previous snapshot, and raise alerts."""
    org = _resolve_org(x_api_key, "monitoring.scan")
    portfolio = _get_org_portfolio(portfolio_id, org)
    return monitoring_scheduler.scan_portfolio(portfolio)


@platform_router.get("/api/monitoring/status")
def monitoring_status(x_api_key: ApiKeyHeader = None) -> dict[str, Any]:
    _resolve_org(x_api_key, "monitoring.status")
    status = monitoring_scheduler.status()
    status["capacity"] = {**scan_gate.status(), **job_manager.stats()}
    return status


@platform_router.get("/api/alerts")
def list_alerts(
    portfolio_id: str | None = None,
    unacknowledged_only: bool = False,
    limit: int = 100,
    x_api_key: ApiKeyHeader = None,
) -> list[dict[str, Any]]:
    org = _resolve_org(x_api_key, "alerts.list")
    org_filter = None if org["org_id"] in {"admin", "default"} else org["org_id"]
    return alert_store.list(
        org_id=org_filter,
        portfolio_id=portfolio_id,
        include_acknowledged=not unacknowledged_only,
        limit=limit,
    )


@platform_router.post("/api/alerts/{alert_id}/ack")
def acknowledge_alert(alert_id: str, x_api_key: ApiKeyHeader = None) -> dict[str, Any]:
    _resolve_org(x_api_key, "alerts.ack")
    alert = alert_store.acknowledge(alert_id)
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found.")
    return alert


# ---------------------------------------------------------------- deep analysis


@platform_router.post("/api/analyze/deep")
def analyze_deep(payload: dict[str, Any], x_api_key: ApiKeyHeader = None) -> dict[str, Any]:
    """Full real-imagery analysis: true-color images, cloud-masked multi-index change
    detection with adaptive thresholds, and a historical archive timeline.

    Runs synchronously (typically 20-60s). Set {"background": true} to run as a job.
    """
    org = _resolve_org(x_api_key, "analyze.deep")
    if "aoi" not in payload:
        raise HTTPException(status_code=400, detail="Send an AOI polygon.")
    if payload.get("background"):
        try:
            job = job_manager.submit(
                job_type="analysis:deep",
                payload=payload,
                func=run_deep_live_analysis,
                on_success=storage_service.save_analysis,
            )
        except JobQueueFullError as exc:
            raise HTTPException(status_code=429, detail=str(exc), headers={"Retry-After": "60"}) from exc
        return job_to_dict(job, include_result=False)
    # Inline scans wait briefly for a scan slot; when saturated the client gets a
    # 429 and should resubmit with {"background": true} instead of holding a request open.
    payload.setdefault("scan_wait_seconds", get_settings().inline_scan_wait_seconds)
    try:
        analysis = run_deep_live_analysis(payload)
    except ScanCapacityError as exc:
        raise HTTPException(status_code=429, detail=str(exc), headers={"Retry-After": "30"}) from exc
    except (ValueError, LiveSatelliteProcessingError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return storage_service.save_analysis(analysis)


# ---------------------------------------------------------------- reports


@platform_router.post("/api/reports/asset")
def asset_report(payload: dict[str, Any], x_api_key: ApiKeyHeader = None) -> dict[str, Any]:
    """Build an underwriting report for one asset, from a stored analysis or a fresh run."""
    _resolve_org(x_api_key, "reports.asset")
    asset_id = payload.get("asset_id")
    if asset_id and not payload.get("aoi"):
        analysis = storage_service.get_by_asset_id(str(asset_id))
        if not analysis:
            raise HTTPException(status_code=404, detail="No stored analysis for this asset_id. Send a full analysis payload instead.")
    else:
        try:
            analysis = run_asset_risk_analysis(payload)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    report_format = str(payload.get("format", "html")).lower()
    if report_format == "pdf":
        try:
            path = save_asset_report_pdf(analysis)
        except RuntimeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"message": "Asset PDF report created.", "file_path": str(path)}

    html_text = build_asset_report_html(analysis)
    path = save_report_html(html_text, f"{analysis['asset']['asset_id']}_risk_report")
    return {"message": "Asset HTML report created.", "file_path": str(path), "html": html_text}


@platform_router.post("/api/reports/narrative")
def narrative_report(payload: dict[str, Any], x_api_key: ApiKeyHeader = None) -> dict[str, Any]:
    """Write a long-form (1,800-3,000 word) narrative risk report for a stored analysis.

    Uses the Gemini API when GEMINI_API_KEY is configured (the free tier is
    sufficient); otherwise a deterministic local composer writes the same
    report structure offline. Either way, every fact comes from the analysis.
    """
    _resolve_org(x_api_key, "reports.narrative")
    asset_id = payload.get("asset_id")
    if not asset_id:
        raise HTTPException(status_code=400, detail="Send the asset_id of a stored analysis.")
    analysis = storage_service.get_by_asset_id(str(asset_id))
    if not analysis:
        raise HTTPException(status_code=404, detail="No stored analysis for this asset_id. Run an analysis first.")
    report = build_narrative_report(analysis)
    path = save_report_text(report["report_markdown"], f"{asset_id}_narrative_report")
    return {"message": "Narrative report created.", "file_path": str(path), **report}


@platform_router.post("/api/reports/portfolio/{portfolio_id}")
def portfolio_report(
    portfolio_id: str,
    payload: dict[str, Any] | None = None,
    x_api_key: ApiKeyHeader = None,
) -> dict[str, Any]:
    org = _resolve_org(x_api_key, "reports.portfolio")
    portfolio = _get_org_portfolio(portfolio_id, org)
    snapshot = portfolio_store.latest_snapshot(portfolio_id)
    if not snapshot:
        snapshot = run_portfolio_analysis(portfolio)

    report_format = str((payload or {}).get("format", "html")).lower()
    if report_format == "pdf":
        try:
            path = save_portfolio_report_pdf(portfolio.to_dict(include_assets=False), snapshot)
        except RuntimeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"message": "Portfolio PDF report created.", "file_path": str(path)}

    html_text = build_portfolio_report_html(portfolio.to_dict(include_assets=False), snapshot)
    path = save_report_html(html_text, f"{portfolio_id}_portfolio_report")
    return {"message": "Portfolio HTML report created.", "file_path": str(path), "html": html_text}


@platform_router.get("/api/reports/support")
def report_support() -> dict[str, Any]:
    return {"html": {"available": True}, "pdf": pdf_support_status()}


# ---------------------------------------------------------------- tenants & usage


@platform_router.get("/api/plans")
def list_plans() -> dict[str, Any]:
    return PLANS


@platform_router.post("/api/admin/orgs")
def create_org(payload: dict[str, Any], x_api_key: ApiKeyHeader = None) -> dict[str, Any]:
    """Create an organization and return its API key (shown only once)."""
    _require_admin(x_api_key)
    name = str(payload.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Send an organization name.")
    try:
        return tenant_registry.create_org(name=name, plan=str(payload.get("plan", "starter")))
    except TenantError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@platform_router.get("/api/admin/orgs")
def list_orgs(x_api_key: ApiKeyHeader = None) -> list[dict[str, Any]]:
    _require_admin(x_api_key)
    return tenant_registry.list()


@platform_router.post("/api/admin/orgs/{org_id}/rotate-key")
def rotate_org_key(org_id: str, x_api_key: ApiKeyHeader = None) -> dict[str, Any]:
    _require_admin(x_api_key)
    try:
        return tenant_registry.rotate_key(org_id)
    except TenantError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@platform_router.post("/api/admin/orgs/{org_id}/plan")
def set_org_plan(org_id: str, payload: dict[str, Any], x_api_key: ApiKeyHeader = None) -> dict[str, Any]:
    _require_admin(x_api_key)
    try:
        return tenant_registry.set_plan(org_id, str(payload.get("plan", "")))
    except TenantError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@platform_router.delete("/api/admin/orgs/{org_id}")
def deactivate_org(org_id: str, x_api_key: ApiKeyHeader = None) -> dict[str, Any]:
    _require_admin(x_api_key)
    try:
        return tenant_registry.deactivate(org_id)
    except TenantError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@platform_router.get("/api/admin/orgs/{org_id}/usage")
def org_usage(org_id: str, x_api_key: ApiKeyHeader = None) -> dict[str, Any]:
    _require_admin(x_api_key)
    org = tenant_registry.get(org_id)
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found.")
    return usage_meter.usage_report(org_id, org["limits"]["monthly_call_quota"])


@platform_router.get("/api/usage")
def my_usage(x_api_key: ApiKeyHeader = None) -> dict[str, Any]:
    """Current organization's usage against its plan. Not metered itself."""
    if not tenant_registry.has_orgs():
        if not check_api_key(x_api_key):
            raise HTTPException(status_code=401, detail="Invalid or missing API key.")
        return {"org_id": "default", "message": "No organizations created yet; usage metering is off."}
    if _is_admin(x_api_key):
        return {"org_id": "admin", "message": "Admin key is not metered."}
    org = tenant_registry.resolve_key(x_api_key)
    if not org:
        raise HTTPException(status_code=401, detail="Invalid or missing API key.")
    return usage_meter.usage_report(org["org_id"], org["limits"]["monthly_call_quota"])
