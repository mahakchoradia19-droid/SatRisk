from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, Callable

from app.analytics.accumulation import build_accumulation
from app.pipeline.analysis import run_asset_risk_analysis
from app.portfolio.models import Portfolio, PortfolioAsset
from app.portfolio.store import PortfolioStore, portfolio_store
from app.utils.geo import centroid_from_polygon

RISK_LEVEL_ORDER = ["low", "moderate", "high", "severe"]

AnalysisFunction = Callable[[dict[str, Any]], dict[str, Any]]


def run_portfolio_analysis(
    portfolio: Portfolio,
    store: PortfolioStore | None = None,
    analysis_func: AnalysisFunction | None = None,
) -> dict[str, Any]:
    """Run risk analysis for every asset in a portfolio and aggregate the results.

    Each asset failure is captured per-asset instead of failing the whole batch,
    because a 5,000-asset scan must not die on one malformed AOI.
    """
    store = store or portfolio_store
    analysis_func = analysis_func or analysis_function_for_mode(portfolio.analysis_mode)

    asset_results: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    for asset in portfolio.assets:
        try:
            analysis = analysis_func(_asset_request(asset, portfolio.analysis_mode))
            _save_asset_analysis(analysis)
            asset_results.append(_asset_result(asset, analysis))
        except Exception as exc:  # noqa: BLE001 - one bad asset must not kill the batch.
            failures.append({"asset_id": asset.asset_id, "asset_name": asset.asset_name, "error": str(exc)})

    snapshot = {
        "portfolio_id": portfolio.portfolio_id,
        "portfolio_name": portfolio.name,
        "scanned_at": datetime.now(UTC).isoformat(),
        "analysis_mode": portfolio.analysis_mode,
        "summary": summarize_portfolio(asset_results, failures),
        "assets": asset_results,
        "failures": failures,
    }
    store.save_snapshot(portfolio.portfolio_id, snapshot)
    return snapshot


def summarize_portfolio(
    asset_results: list[dict[str, Any]],
    failures: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Aggregate per-asset results into the numbers a portfolio manager acts on."""
    failures = failures or []
    total_value = sum(item["value"] for item in asset_results)
    level_counts = {level: 0 for level in RISK_LEVEL_ORDER}
    value_by_level = {level: 0.0 for level in RISK_LEVEL_ORDER}
    for item in asset_results:
        level = item["risk_level"] if item["risk_level"] in level_counts else "moderate"
        level_counts[level] += 1
        value_by_level[level] += item["value"]

    high_risk_levels = {"high", "severe"}
    value_at_risk = sum(value for level, value in value_by_level.items() if level in high_risk_levels)
    weighted_score = (
        sum(item["risk_score"] * item["value"] for item in asset_results) / total_value
        if total_value > 0
        else (sum(item["risk_score"] for item in asset_results) / len(asset_results) if asset_results else 0.0)
    )

    top_risks = sorted(asset_results, key=lambda item: (item["risk_score"], item["value"]), reverse=True)[:10]

    portfolio_eal = sum(item.get("expected_annual_loss") or 0.0 for item in asset_results)

    return {
        "asset_count": len(asset_results),
        "failed_count": len(failures),
        "total_value": round(total_value, 2),
        "portfolio_expected_annual_loss": round(portfolio_eal, 2),
        "value_at_risk": round(value_at_risk, 2),
        "value_at_risk_ratio": round(value_at_risk / total_value, 4) if total_value > 0 else 0.0,
        "value_weighted_risk_score": round(weighted_score, 2),
        "risk_level_counts": level_counts,
        "value_by_risk_level": {level: round(value, 2) for level, value in value_by_level.items()},
        "accumulation": build_accumulation(asset_results),
        "top_risks": [
            {
                "asset_id": item["asset_id"],
                "asset_name": item["asset_name"],
                "risk_score": item["risk_score"],
                "risk_level": item["risk_level"],
                "value": item["value"],
                "region": item.get("region"),
            }
            for item in top_risks
        ],
    }


def diff_snapshots(previous: dict[str, Any] | None, current: dict[str, Any]) -> list[dict[str, Any]]:
    """Compare two portfolio scans and return per-asset risk changes."""
    if not previous:
        return []
    previous_by_id = {item["asset_id"]: item for item in previous.get("assets", [])}
    changes: list[dict[str, Any]] = []
    for item in current.get("assets", []):
        old = previous_by_id.get(item["asset_id"])
        if not old:
            changes.append(
                {
                    "asset_id": item["asset_id"],
                    "asset_name": item["asset_name"],
                    "change_type": "new_asset",
                    "previous_score": None,
                    "current_score": item["risk_score"],
                    "previous_level": None,
                    "current_level": item["risk_level"],
                    "score_delta": None,
                }
            )
            continue
        delta = item["risk_score"] - old["risk_score"]
        level_changed = item["risk_level"] != old["risk_level"]
        if delta != 0 or level_changed:
            changes.append(
                {
                    "asset_id": item["asset_id"],
                    "asset_name": item["asset_name"],
                    "change_type": "risk_change",
                    "previous_score": old["risk_score"],
                    "current_score": item["risk_score"],
                    "previous_level": old["risk_level"],
                    "current_level": item["risk_level"],
                    "score_delta": delta,
                }
            )
    return changes


def analysis_function_for_mode(mode: str) -> AnalysisFunction:
    """Pick the per-asset analysis pipeline from the portfolio's analysis_mode."""
    normalized = (mode or "demo").strip().lower()
    if normalized in {"deep", "deep-live"}:
        from app.pipeline.deep_analysis import run_deep_live_analysis

        return run_deep_live_analysis
    if normalized in {"live", "sentinel2", "sentinel-2", "optical"}:
        from app.pipeline.live_analysis import run_live_sentinel2_analysis

        return run_live_sentinel2_analysis
    if normalized in {"sar", "sentinel1", "sentinel-1", "live-sar"}:
        from app.pipeline.live_analysis import run_live_sentinel1_analysis

        return run_live_sentinel1_analysis
    return run_asset_risk_analysis


def _save_asset_analysis(analysis: dict[str, Any]) -> None:
    """Persist each asset analysis so per-asset reports and drill-down work after a scan."""
    try:
        from app.storage.service import storage_service

        storage_service.save_analysis(analysis)
    except Exception:  # noqa: BLE001 - storage problems must not fail the batch itself.
        pass


def _asset_request(asset: PortfolioAsset, analysis_mode: str) -> dict[str, Any]:
    request: dict[str, Any] = {
        "asset_id": asset.asset_id,
        "asset_name": asset.asset_name,
        "aoi": asset.aoi,
        "analysis_mode": analysis_mode,
    }
    if analysis_mode not in {"demo", "local"}:
        # Live batch scans anchor on the most recent imagery and skip per-asset
        # images/history: a 1,000-asset snapshot must not carry 3,000 PNGs.
        request.setdefault("event_date", (datetime.now(UTC).date() - timedelta(days=12)).isoformat())
        request.setdefault("include_images", False)
        request.setdefault("include_history", False)
        request.setdefault("asset_value", asset.value)
        request.setdefault("asset_category", asset.category)
    return request


def _asset_result(asset: PortfolioAsset, analysis: dict[str, Any]) -> dict[str, Any]:
    risk = analysis.get("risk", {})
    decision = analysis.get("decision", {})
    asset_block = analysis.get("asset", {})
    geo = analysis.get("geo_context", {})
    lon, lat = centroid_from_polygon(asset.aoi)
    return {
        "asset_id": asset.asset_id,
        "asset_name": asset.asset_name,
        "category": asset.category,
        "value": asset.value,
        "latitude": asset_block.get("latitude", round(lat, 5)),
        "longitude": asset_block.get("longitude", round(lon, 5)),
        "region": geo.get("nearest_region"),
        "risk_score": risk.get("score", 0),
        "risk_level": risk.get("level", "unknown"),
        "main_reasons": risk.get("main_reasons", []),
        "recommended_action": decision.get("recommended_action"),
        "confidence": decision.get("confidence"),
        "expected_annual_loss": analysis.get("financial", {}).get("expected_annual_loss"),
        "annual_flood_probability": analysis.get("flood_frequency", {}).get(
            "empirical_annual_flood_probability"
        ),
        "metrics": {
            "new_water_ratio": analysis.get("metrics", {}).get("new_water_ratio"),
            "asset_exposure_ratio": analysis.get("metrics", {}).get("asset_exposure_ratio"),
            "built_up_expansion_ratio": analysis.get("metrics", {}).get("built_up_expansion_ratio"),
            "vegetation_stress_ratio": analysis.get("metrics", {}).get("vegetation_stress_ratio"),
        },
    }
