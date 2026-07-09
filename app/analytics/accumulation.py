from __future__ import annotations

"""Portfolio accumulation intelligence.

Per-asset scores answer "does this site flood?". An insurer or lender with a
book of assets needs the next question: "how much of my value floods *at the
same time*?" A single monsoon event or cyclone hits a whole region at once, so
geographically clustered exposure is correlated exposure. This module turns a
list of scored assets into the accumulation view an underwriting/cat desk acts
on:

- spatial clusters of nearby assets (correlated by a shared flood driver),
- a concentration index (how lopsided the book is toward one cluster),
- the single-event PML: the loss if the worst-exposed cluster floods together.

All deterministic, no dependencies beyond the geo prior used for region names.
"""

from typing import Any

from app.analytics.geo_prior import _haversine_km, nearest_place

# Assets within this distance share a plausible single flood event (a regional
# monsoon spell or cyclone footprint is hundreds of km wide; 75 km groups a
# metro and its industrial belt without merging unrelated basins).
CLUSTER_RADIUS_KM = 75.0

# Share of an asset's value lost if its region floods in one severe event,
# by the asset's own risk level. A screening accumulation factor, not a cat
# model: a severe-rated site loses far more in a regional event than a
# moderate one, so a cluster of severe coastal hubs outranks a lone moderate DC.
EVENT_DAMAGE_BY_LEVEL = {"severe": 0.45, "high": 0.30, "moderate": 0.12, "low": 0.0}

# Risk levels whose value counts as "exposed" to a regional event (for display).
_EVENT_LEVELS = {"moderate", "high", "severe"}


def build_accumulation(asset_results: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute the portfolio accumulation view from scored asset results."""
    located = [a for a in asset_results if a.get("latitude") is not None and a.get("longitude") is not None]
    total_value = sum(float(a.get("value") or 0.0) for a in asset_results)
    if not located or total_value <= 0:
        return {
            "available": False,
            "reason": "Assets need coordinates and value for accumulation analysis.",
        }

    clusters = _cluster_assets(located)
    for cluster in clusters:
        _enrich_cluster(cluster, total_value)
    clusters.sort(key=lambda c: c["single_event_pml"], reverse=True)

    largest = clusters[0]
    concentration = _concentration_index(clusters, total_value)

    return {
        "available": True,
        "cluster_count": len(clusters),
        "cluster_radius_km": CLUSTER_RADIUS_KM,
        "total_value": round(total_value, 2),
        "single_event_pml": largest["single_event_pml"],
        "single_event_pml_ratio": round(largest["single_event_pml"] / total_value, 4),
        "worst_cluster": {
            "region": largest["region"],
            "asset_count": largest["asset_count"],
            "value": largest["value"],
            "value_share": largest["value_share"],
            "exposed_value": largest["exposed_value"],
            "asset_ids": largest["asset_ids"],
        },
        "concentration_index": concentration,
        "concentration_verdict": _concentration_verdict(concentration, len(clusters)),
        "clusters": [
            {
                "region": c["region"],
                "asset_count": c["asset_count"],
                "value": c["value"],
                "value_share": c["value_share"],
                "exposed_value": c["exposed_value"],
                "single_event_pml": c["single_event_pml"],
                "centroid": c["centroid"],
                "max_risk_level": c["max_risk_level"],
            }
            for c in clusters[:8]
        ],
        "interpretation": _interpretation(largest, concentration, total_value, len(clusters)),
    }


def _cluster_assets(assets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Greedy single-link-ish clustering by great-circle distance to a growing centroid."""
    clusters: list[dict[str, Any]] = []
    for asset in assets:
        lat, lon = float(asset["latitude"]), float(asset["longitude"])
        placed = False
        for cluster in clusters:
            clat, clon = cluster["_sum_lat"] / cluster["asset_count"], cluster["_sum_lon"] / cluster["asset_count"]
            if _haversine_km(lat, lon, clat, clon) <= CLUSTER_RADIUS_KM:
                cluster["_members"].append(asset)
                cluster["_sum_lat"] += lat
                cluster["_sum_lon"] += lon
                cluster["asset_count"] += 1
                placed = True
                break
        if not placed:
            clusters.append(
                {"_members": [asset], "_sum_lat": lat, "_sum_lon": lon, "asset_count": 1}
            )
    return clusters


def _enrich_cluster(cluster: dict[str, Any], total_value: float) -> None:
    members = cluster["_members"]
    lat = cluster["_sum_lat"] / cluster["asset_count"]
    lon = cluster["_sum_lon"] / cluster["asset_count"]
    value = sum(float(m.get("value") or 0.0) for m in members)
    # Value exposed to a single regional event: assets rated moderate or worse.
    exposed = sum(
        float(m.get("value") or 0.0)
        for m in members
        if str(m.get("risk_level")) in _EVENT_LEVELS
    )
    # Modelled loss if this cluster floods together, weighted by each asset's risk.
    single_event_loss = sum(
        float(m.get("value") or 0.0) * EVENT_DAMAGE_BY_LEVEL.get(str(m.get("risk_level")), 0.0)
        for m in members
    )
    levels = [str(m.get("risk_level")) for m in members]
    order = ["low", "moderate", "high", "severe"]
    max_level = max(levels, key=lambda lvl: order.index(lvl) if lvl in order else 0) if levels else "low"

    cluster["centroid"] = {"latitude": round(lat, 4), "longitude": round(lon, 4)}
    cluster["region"] = nearest_place(lat, lon)
    cluster["value"] = round(value, 2)
    cluster["value_share"] = round(value / total_value, 4) if total_value else 0.0
    cluster["exposed_value"] = round(exposed, 2)
    cluster["single_event_pml"] = round(single_event_loss, 2)
    cluster["max_risk_level"] = max_level
    cluster["asset_ids"] = [m.get("asset_id") for m in members]


def _concentration_index(clusters: list[dict[str, Any]], total_value: float) -> float:
    """Herfindahl-Hirschman index on value-by-cluster, 0 (spread) to 1 (all in one)."""
    if total_value <= 0:
        return 0.0
    return round(sum((c["value"] / total_value) ** 2 for c in clusters), 4)


def _concentration_verdict(index: float, cluster_count: int) -> str:
    if cluster_count <= 1:
        return "single-region — the entire book shares one flood exposure"
    if index >= 0.5:
        return "highly concentrated — most value sits in one flood region"
    if index >= 0.25:
        return "concentrated — a single event could hit a large share of the book"
    return "well diversified across flood regions"


def _interpretation(
    largest: dict[str, Any], concentration: float, total_value: float, cluster_count: int
) -> str:
    pml = largest["single_event_pml"]
    share = largest["value_share"]
    return (
        f"The book spans {cluster_count} flood region(s). Its largest accumulation is the "
        f"{largest['region']} cluster, holding {_pct(share)} of total value across "
        f"{largest['asset_count']} asset(s). If that cluster floods in a single severe event, the "
        f"modelled loss (single-event PML) is about {pml:,.0f} — {_pct(pml / total_value)} of the "
        f"whole portfolio at once. This correlated exposure is invisible to per-asset scoring and "
        f"is the number a reinsurance or accumulation desk underwrites against."
    )


def _pct(value: float) -> str:
    return f"{value * 100:.0f}%"
