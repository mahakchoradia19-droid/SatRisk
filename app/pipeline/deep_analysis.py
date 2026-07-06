from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

import numpy as np

from app.analytics.financial import estimate_flood_financials
from app.analytics.flood_frequency import (
    build_flood_frequency,
    frequency_for_response,
    render_occurrence_heatmap,
)
from app.analytics.terrain import analyze_terrain, terrain_for_response
from app.config.settings import get_settings
from app.imagery.indices import (
    SceneIndices,
    compute_scene_indices,
    masked_mean,
    masked_ratio,
    otsu_threshold,
)
from app.imagery.timeseries import build_history_timeseries
from app.imagery.truecolor import _resize_nearest
from app.imagery.truecolor import (
    draw_asset_marker,
    overlay_mask_on_rgb,
    read_truecolor_rgb,
    rgb_to_png_data_uri,
)
from app.pipeline.live_satellite import LiveSatelliteProcessingError
from app.pipeline.raster_math import clean_binary_mask, keep_components_at_least
from app.pipeline.raster_vectorize import mask_to_geojson_features_with_rasterio
from app.pipeline.risk import calculate_risk_score
from app.pipeline.scan_gate import scan_gate
from app.rag.simple_rag import explain_risk
from app.satellite.planetary_computer import sign_stac_item_if_possible
from app.satellite.scene_planner import make_scene_search_plan
from app.utils.geo import feature_collection, validate_polygon


def run_deep_live_analysis(payload: dict[str, Any]) -> dict[str, Any]:
    """Full real-imagery analysis for an AOI.

    Pipeline:
    1. Find the best real before/after Sentinel-2 scenes around the event date.
    2. Read green/red/NIR/SWIR bands, mask clouds with the scene classification layer.
    3. Detect water with a per-scene adaptive Otsu threshold on NDWI (not a fixed cutoff).
    4. Detect vegetation stress (NDVI drop) and built-up change (NDBI rise) between scenes.
    5. Score risk from the real change metrics.
    6. Attach the actual true-color satellite images (before, after, after + flood overlay).
    7. Optionally sample the archive back to 2015 for index trends and anomaly flags.

    Concurrency: acquires a global scan slot before touching any raster data, so
    inline requests, background jobs, portfolio batches, and the monitoring
    scheduler share one memory budget. `scan_wait_seconds` in the payload bounds
    the wait (inline API calls); without it the scan queues until a slot frees.
    """
    wait = payload.get("scan_wait_seconds")
    with scan_gate.slot(None if wait is None else float(wait)):
        return _run_deep_analysis(payload)


def _run_deep_analysis(payload: dict[str, Any]) -> dict[str, Any]:
    aoi = validate_polygon(payload["aoi"])
    asset_id = str(payload.get("asset_id") or "deep-analysis-asset")
    asset_name = str(payload.get("asset_name") or "Deep Analysis Asset")
    event_date = date.fromisoformat(payload.get("event_date", "2024-07-15"))
    # Clamp client-supplied sizes to the configured ceiling: max_size**2 floats is
    # the working-array footprint per band, and requests must not set the budget.
    size_ceiling = get_settings().raster_window_max_size
    max_size = min(int(payload.get("max_size", 256)), size_ceiling)
    image_size = min(int(payload.get("image_size", 512)), max(size_ceiling, 512))
    minimum_flood_pixels = int(payload.get("minimum_flood_pixels", 8))
    include_images = bool(payload.get("include_images", True))
    include_history = bool(payload.get("include_history", True))
    include_terrain = bool(payload.get("include_terrain", True))
    include_frequency = bool(payload.get("include_frequency", True))
    asset_value = float(payload.get("asset_value", 0.0))
    asset_category = str(payload.get("asset_category", "unspecified"))

    before_candidates, after_candidates = _find_scene_candidates(aoi, event_date, payload)
    before, before_item = _clearest_scene_indices(before_candidates, aoi, max_size)
    after, after_item = _clearest_scene_indices(after_candidates, aoi, max_size)

    rows = min(before.ndwi.shape[0], after.ndwi.shape[0])
    cols = min(before.ndwi.shape[1], after.ndwi.shape[1])
    before, after = _crop(before, rows, cols), _crop(after, rows, cols)
    valid = before.valid_mask & after.valid_mask

    # Water via adaptive Otsu on each scene's own NDWI distribution, clamped to a
    # physically plausible range: Otsu always finds *a* split, and on a dry AOI
    # that split can drift into damp-soil NDWI values well below zero.
    before_threshold = _clamp_water_threshold(otsu_threshold(before.ndwi, valid))
    after_threshold = _clamp_water_threshold(otsu_threshold(after.ndwi, valid))
    before_water = (before.ndwi >= before_threshold) & valid
    after_water = (after.ndwi >= after_threshold) & valid
    new_water = keep_components_at_least(
        clean_binary_mask(after_water & ~before_water), minimum_flood_pixels
    )

    # Terrain (real DEM) and empirical flood frequency (years of observations).
    # Both are best-effort: their absence degrades the analysis, not the request.
    terrain: dict[str, Any] = {}
    if include_terrain:
        try:
            terrain = analyze_terrain(aoi, endpoint=payload.get("endpoint"))
        except LiveSatelliteProcessingError as exc:
            terrain = {"error": str(exc)}

    frequency: dict[str, Any] = {}
    if include_frequency:
        try:
            frequency = build_flood_frequency(
                aoi=aoi,
                end_date=event_date,
                years=payload.get("history_years", None),
                samples=int(payload.get("frequency_samples", 16)),
                endpoint=payload.get("endpoint"),
            )
        except LiveSatelliteProcessingError as exc:
            frequency = {"error": str(exc)}

    # The decisive correction: subtract permanent water (sea, rivers, lakes) from the
    # change masks. Without this, any coastal AOI reads as heavily "flooded" and tide
    # or waterline wobble between scenes registers as new flood water.
    permanent_mask = frequency.get("permanent_water_mask")
    if permanent_mask is not None:
        permanent_on_grid = _resize_nearest(permanent_mask, new_water.shape)
        new_water = new_water & ~permanent_on_grid
        flood_water = after_water & ~permanent_on_grid
    else:
        permanent_on_grid = None
        flood_water = after_water

    # Real terrain overlap: is the detected new water sitting in low pockets?
    low_lying_mask = terrain.get("low_lying_mask")
    if low_lying_mask is not None:
        low_on_grid = _resize_nearest(low_lying_mask, new_water.shape)
        low_elevation_overlap = masked_ratio(new_water & low_on_grid, valid)
        mean_elevation_risk = float(terrain.get("low_lying_fraction", 0.0))
    else:
        low_elevation_overlap = 0.0
        mean_elevation_risk = 0.0

    # Vegetation stress: meaningful NDVI drop where vegetation existed before.
    ndvi_drop = before.ndvi - after.ndvi
    vegetation_stress = keep_components_at_least(
        clean_binary_mask((ndvi_drop >= 0.15) & (before.ndvi >= 0.35) & valid), minimum_flood_pixels
    )

    # Built-up expansion: NDBI rise where it was not built-up before.
    ndbi_rise = after.ndbi - before.ndbi
    built_up_expansion = keep_components_at_least(
        clean_binary_mask((ndbi_rise >= 0.10) & (before.ndbi < 0.0) & valid), minimum_flood_pixels
    )

    metrics = {
        "current_water_ratio": masked_ratio(flood_water, valid),
        "total_water_ratio_incl_permanent": masked_ratio(after_water, valid),
        "new_water_ratio": masked_ratio(new_water, valid),
        "built_up_overlap": masked_ratio(new_water & (after.ndbi >= 0.0), valid),
        "built_up_expansion_ratio": masked_ratio(built_up_expansion, valid),
        "vegetation_stress_ratio": masked_ratio(vegetation_stress, valid),
        "low_elevation_overlap": round(low_elevation_overlap, 4),
        "mean_elevation_risk_in_flood": round(mean_elevation_risk, 4),
        "road_exposure": 0.0,
        "mean_ndwi_change": round(
            masked_mean(after.ndwi, valid) - masked_mean(before.ndwi, valid), 4
        ),
        "mean_ndvi_change": round(
            masked_mean(after.ndvi, valid) - masked_mean(before.ndvi, valid), 4
        ),
        "usable_pixel_ratio": round(float(valid.sum()) / valid.size if valid.size else 0.0, 4),
    }
    risk = calculate_risk_score(metrics, payload.get("risk_sensitivity", "balanced"))
    risk_score, risk_level_name, risk_reasons = _blend_risk_with_history(
        risk.score, list(risk.main_reasons), frequency
    )

    financial: dict[str, Any] = {}
    annual_probability = frequency.get("empirical_annual_flood_probability")
    if asset_value > 0 and annual_probability is not None:
        financial = estimate_flood_financials(
            asset_value=asset_value,
            annual_flood_probability=float(annual_probability),
            risk_level=risk_level_name,
            terrain=terrain if "error" not in terrain else None,
            category=asset_category,
            flood_extent=frequency.get("land_flood_prone_fraction"),
        )

    layers = {}
    if after.transform is not None and after.crs is not None:
        layers = {
            "new_flood_water": feature_collection(
                mask_to_geojson_features_with_rasterio(
                    new_water, transform=after.transform, src_crs=after.crs,
                    min_area_pixels=minimum_flood_pixels,
                )
            ),
            "vegetation_stress": feature_collection(
                mask_to_geojson_features_with_rasterio(
                    vegetation_stress, transform=after.transform, src_crs=after.crs,
                    min_area_pixels=minimum_flood_pixels,
                )
            ),
            "built_up_expansion": feature_collection(
                mask_to_geojson_features_with_rasterio(
                    built_up_expansion, transform=after.transform, src_crs=after.crs,
                    min_area_pixels=minimum_flood_pixels,
                )
            ),
        }

    imagery: dict[str, Any] = {}
    if include_images:
        imagery = _build_imagery(before_item, after_item, aoi, new_water, image_size, frequency)

    history: dict[str, Any] = {}
    if include_history:
        try:
            history = build_history_timeseries(
                aoi=aoi,
                end_date=event_date,
                years=payload.get("history_years", 3),
                samples=int(payload.get("history_samples", 8)),
                endpoint=payload.get("endpoint"),
            )
        except LiveSatelliteProcessingError as exc:
            history = {"error": str(exc)}

    explanation = explain_risk(
        asset_name=asset_name,
        risk_level=risk_level_name,
        risk_score=risk_score,
        metrics=metrics,
        reasons=risk_reasons,
    )

    return {
        "asset": {"asset_id": asset_id, "asset_name": asset_name, "analysis_mode": "deep-live"},
        "run": {
            "generated_at": datetime.now(UTC).isoformat(),
            "source": "real Sentinel-2 L2A imagery (cloud-masked, adaptive thresholds)",
            "event_date": event_date.isoformat(),
            "note": (
                "Water is detected with a per-scene Otsu-adaptive NDWI threshold; clouds are "
                "masked using the Sentinel-2 scene classification layer; vegetation stress and "
                "built-up change come from NDVI/NDBI differencing between real acquisitions."
            ),
        },
        "satellite": {
            "before_scene": _scene_summary(before_item),
            "after_scene": _scene_summary(after_item),
            "ndwi_thresholds": {"before": round(before_threshold, 4), "after": round(after_threshold, 4)},
            "cloud_fraction": {"before": before.cloud_fraction, "after": after.cloud_fraction},
        },
        "data_quality": _data_quality(metrics["usable_pixel_ratio"]),
        "risk": {"score": risk_score, "level": risk_level_name, "main_reasons": risk_reasons},
        "metrics": metrics,
        "terrain": terrain_for_response(terrain) if terrain else {},
        "flood_frequency": frequency_for_response(frequency) if frequency else {},
        "financial": financial,
        "findings": _build_findings(metrics, terrain, frequency, financial, risk_level_name),
        "layers": layers,
        "imagery": imagery,
        "history": history,
        "explanation": explanation,
    }


def _build_findings(
    metrics: dict[str, Any],
    terrain: dict[str, Any],
    frequency: dict[str, Any],
    financial: dict[str, Any],
    risk_level: str,
) -> list[dict[str, str]]:
    """Turn the numbers into an evidence-backed narrative an underwriter can read."""
    findings: list[dict[str, str]] = []

    if frequency and "error" not in frequency:
        years = frequency.get("years_observed", [])
        flood_years = frequency.get("flood_years", [])
        probability = frequency.get("empirical_annual_flood_probability", 0.0)
        classification = frequency.get("pixel_classification", {})
        findings.append(
            {
                "title": "Observed flood history",
                "detail": (
                    f"Across {frequency.get('observation_count', 0)} cloud-free satellite observations "
                    f"spanning {len(years)} years ({years[0]}–{years[-1] if years else ''}), flooding on land "
                    f"was observed in {len(flood_years)} year(s)"
                    + (f" ({', '.join(flood_years)})" if flood_years else "")
                    + f". That is an empirical annual flood probability of {probability:.0%} — measured from "
                    "what the satellites actually saw, not modeled."
                ),
            }
        )
        permanent = classification.get("permanent_water_fraction", 0.0)
        if permanent > 0.05:
            findings.append(
                {
                    "title": "Permanent water correctly separated",
                    "detail": (
                        f"{permanent:.0%} of the area is permanent water (sea, river, or lake — wet in at "
                        "least 75% of all observations). This water is excluded from flood detection, so "
                        "tides and waterline shifts do not masquerade as flood events."
                    ),
                }
            )
        flood_prone = frequency.get("land_flood_prone_fraction", 0.0)
        if flood_prone > 0.02:
            findings.append(
                {
                    "title": "Flood-prone land identified",
                    "detail": (
                        f"{flood_prone:.0%} of the land in this area has been observed under water at least "
                        "occasionally (5%+ of observations). These are the pixels that flood in wet years — "
                        "shown in yellow-to-red on the water occurrence map."
                    ),
                }
            )

    if terrain and "error" not in terrain:
        elevation = terrain.get("elevation_m", {})
        findings.append(
            {
                "title": "Terrain exposure",
                "detail": (
                    f"The site sits between {elevation.get('min')}m and {elevation.get('max')}m elevation "
                    f"(mean {elevation.get('mean')}m). {terrain.get('near_sea_level_fraction', 0.0):.0%} of it "
                    f"lies within 2m of sea level and {terrain.get('low_lying_fraction', 0.0):.0%} is in low "
                    f"pockets where runoff collects. {terrain.get('drainage_assessment', '')}"
                ),
            }
        )

    new_water = metrics.get("new_water_ratio", 0.0)
    if new_water > 0.005:
        low_overlap = metrics.get("low_elevation_overlap", 0.0)
        detail = (
            f"Between the before and after scenes, {new_water:.1%} of the observed area became newly "
            "wet on non-permanent land."
        )
        if low_overlap > 0.001:
            detail += f" {low_overlap:.1%} of the area is new water sitting in low-lying pockets — the signature of pooling flood water rather than sensor noise."
        findings.append({"title": "New water detected in this event window", "detail": detail})
    else:
        findings.append(
            {
                "title": "No significant new flooding in this event window",
                "detail": (
                    "After excluding permanent water and cloud-masked pixels, no meaningful new water "
                    "was detected between the before and after scenes. The risk assessment therefore "
                    "rests on the historical flood record and terrain, not on an active event."
                ),
            }
        )

    if financial:
        findings.append(
            {
                "title": "What this means in money",
                "detail": (
                    f"With an asset value of {financial.get('asset_value', 0):,.0f}, the observed flood "
                    f"probability and terrain imply an expected annual loss of "
                    f"{financial.get('expected_annual_loss', 0):,.0f} "
                    f"({financial.get('loss_to_value_ratio', 0):.2%} of value per year), a probable maximum "
                    f"loss of {financial.get('probable_maximum_loss', 0):,.0f} in a severe event, and an "
                    f"indicative annual premium of {financial.get('premium_indication_annual', 0):,.0f}."
                ),
            }
        )

    usable = metrics.get("usable_pixel_ratio", 1.0)
    if usable < 0.3:
        findings.append(
            {
                "title": "Data quality caveat",
                "detail": (
                    f"Only {usable:.0%} of the AOI was cloud-free in both event scenes; treat the event-window "
                    "change numbers as indicative and lean on the multi-year flood history above."
                ),
            }
        )
    return findings


def _find_scene_candidates(
    aoi: dict[str, Any], event_date: date, payload: dict[str, Any]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Find real before/after scene candidates, self-healing against cloudy periods.

    Flood events correlate with cloud cover (monsoons, storms), so the exact
    requested window often has zero usable optical scenes. Each retry widens the
    window and relaxes the cloud limit. Candidates are returned lowest-cloud
    first so the caller can check actual AOI-window cloudiness pixel by pixel.
    """
    attempts = [
        (
            int(payload.get("days_before", 45)),
            int(payload.get("days_after", 15)),
            float(payload.get("cloud_cover_lte", 60)),
        ),
        (75, 45, 85.0),
        (120, 90, 95.0),
    ]
    last_gap: str | None = None
    for days_before, days_after, cloud_lte in attempts:
        plans = make_scene_search_plan(
            aoi=aoi,
            event_date=event_date,
            days_before=days_before,
            days_after=days_after,
            limit=int(payload.get("limit", 10)),
            sentinel2_cloud_cover_lte=cloud_lte,
        )
        before_plan = next(plan for plan in plans if plan.name == "before_sentinel_2")
        after_plan = next(plan for plan in plans if plan.name == "after_sentinel_2")
        before_items = _search_candidates(before_plan.request_body, payload.get("endpoint"))
        after_items = _search_candidates(after_plan.request_body, payload.get("endpoint"))
        if before_items and after_items:
            return before_items, after_items
        last_gap = "before" if not before_items else "after"

    raise LiveSatelliteProcessingError(
        f"No usable Sentinel-2 scenes found for the '{last_gap}' window even after widening to "
        "120/90 days at 95% cloud cover. This AOI/date combination has no optical coverage; "
        "try the SAR pipeline (/api/analyze/live-sar), which sees through clouds."
    )


def _search_candidates(request_body: dict[str, Any], endpoint: str | None) -> list[dict[str, Any]]:
    from app.satellite.stac_client import search_stac_items

    result = search_stac_items(
        bbox=request_body["bbox"],
        date_range=request_body["datetime"],
        collections=request_body["collections"],
        limit=request_body.get("limit", 10),
        cloud_cover_lte=request_body.get("query", {}).get("eo:cloud_cover", {}).get("lte"),
        endpoint=endpoint,
    )
    features = result.get("features", [])
    return sorted(features, key=lambda f: f.get("properties", {}).get("eo:cloud_cover", 100.0))


def _clearest_scene_indices(
    candidates: list[dict[str, Any]],
    aoi: dict[str, Any],
    max_size: int,
    good_enough: float = 0.35,
    max_attempts: int = 3,
) -> tuple[SceneIndices, dict[str, Any]]:
    """Compute indices for candidates in cloud order and keep the clearest AOI window.

    Scene-level cloud metadata describes the whole 100x100km tile; a scene that is
    10% cloudy overall can still be 90% cloudy over a small AOI. Checking the
    actual masked-pixel fraction avoids basing risk numbers on a handful of pixels.
    """
    best: tuple[SceneIndices, dict[str, Any]] | None = None
    errors: list[str] = []
    for candidate in candidates[:max_attempts]:
        signed = sign_stac_item_if_possible(candidate)
        try:
            indices = compute_scene_indices(signed, aoi=aoi, max_size=max_size)
        except LiveSatelliteProcessingError as exc:
            errors.append(str(exc))
            continue
        if best is None or indices.cloud_fraction < best[0].cloud_fraction:
            best = (indices, signed)
        if indices.cloud_fraction <= good_enough:
            break
    if best is None:
        raise LiveSatelliteProcessingError(
            "None of the candidate scenes could be processed: " + "; ".join(errors[:3])
        )
    return best


def _build_imagery(
    before_item: dict[str, Any],
    after_item: dict[str, Any],
    aoi: dict[str, Any],
    new_water: np.ndarray,
    image_size: int,
    frequency: dict[str, Any] | None = None,
) -> dict[str, Any]:
    try:
        before_rgb = read_truecolor_rgb(before_item, aoi=aoi, max_size=image_size)
        after_rgb = read_truecolor_rgb(after_item, aoi=aoi, max_size=image_size)
        overlay_rgb = overlay_mask_on_rgb(after_rgb, new_water)
        imagery = {
            "before_image": rgb_to_png_data_uri(draw_asset_marker(before_rgb)),
            "after_image": rgb_to_png_data_uri(draw_asset_marker(after_rgb)),
            "after_image_flood_overlay": rgb_to_png_data_uri(draw_asset_marker(overlay_rgb)),
            "before_scene_id": before_item.get("id"),
            "after_scene_id": after_item.get("id"),
            "note": "True-color Sentinel-2 pixels of this exact location; red tint marks detected new water.",
            "legend": [
                {"marking": "Yellow crosshair", "meaning": "The asset's exact location at the centre of the analysed area."},
                {"marking": "Red tint (flood overlay image)", "meaning": "New water: pixels wet in the after scene that were dry before, excluding permanent water."},
                {"marking": "Deep blue (occurrence map)", "meaning": "Permanent water — sea, rivers, lakes; wet in three-quarters or more of all observations. Not flooding."},
                {"marking": "Yellow → orange → red ramp (occurrence map)", "meaning": "Flood-prone land, coloured by how often it has been observed under water across the archive — yellow is rare, red is frequent."},
            ],
        }
        occurrence = (frequency or {}).get("occurrence_map")
        permanent = (frequency or {}).get("permanent_water_mask")
        if occurrence is not None and permanent is not None:
            heatmap = render_occurrence_heatmap(occurrence, permanent, base_rgb=after_rgb)
            imagery["water_occurrence_heatmap"] = rgb_to_png_data_uri(draw_asset_marker(heatmap))
        return imagery
    except LiveSatelliteProcessingError as exc:
        return {"error": str(exc)}


def _blend_risk_with_history(
    event_score: int,
    reasons: list[str],
    frequency: dict[str, Any],
) -> tuple[int, str, list[str]]:
    """Floor the event-window risk score with the observed multi-year flood record.

    A quiet before/after pair must not produce a 'low' rating for a site the
    satellite record shows flooding most years — the event window is one sample,
    the history is the distribution.
    """
    from app.pipeline.risk import risk_level

    annual_probability = float(frequency.get("empirical_annual_flood_probability") or 0.0)
    flood_prone = float(frequency.get("land_flood_prone_fraction") or 0.0)
    if annual_probability <= 0.0 and flood_prone <= 0.0:
        return event_score, risk_level(event_score), reasons

    history_floor = int(round(min(90, 55 * annual_probability + 35 * min(1.0, flood_prone * 3))))
    blended = max(event_score, history_floor)
    if blended > event_score:
        flood_years = frequency.get("flood_years", [])
        years_observed = frequency.get("years_observed", [])
        reasons = [
            f"location flooded in {len(flood_years)} of {len(years_observed)} observed years "
            f"({annual_probability:.0%} empirical annual flood probability)",
            *reasons,
        ]
    return blended, risk_level(blended), reasons


def _clamp_water_threshold(value: float, low: float = -0.05, high: float = 0.35) -> float:
    return min(max(value, low), high)


def _data_quality(usable_pixel_ratio: float) -> dict[str, Any]:
    if usable_pixel_ratio >= 0.6:
        grade, note = "good", "Most of the AOI was observed cloud-free in both scenes."
    elif usable_pixel_ratio >= 0.3:
        grade, note = "fair", "A substantial part of the AOI was cloud-masked; treat change metrics as indicative."
    else:
        grade, note = (
            "poor",
            "Most of the AOI was cloud-masked in one or both scenes; change metrics rest on few "
            "pixels. Re-run with a different event window or use the SAR pipeline.",
        )
    return {"grade": grade, "usable_pixel_ratio": usable_pixel_ratio, "note": note}


def _crop(indices: SceneIndices, rows: int, cols: int) -> SceneIndices:
    return SceneIndices(
        item_id=indices.item_id,
        datetime=indices.datetime,
        ndwi=indices.ndwi[:rows, :cols],
        ndvi=indices.ndvi[:rows, :cols],
        ndbi=indices.ndbi[:rows, :cols],
        valid_mask=indices.valid_mask[:rows, :cols],
        cloud_fraction=indices.cloud_fraction,
        transform=indices.transform,
        crs=indices.crs,
    )


def _scene_summary(item: dict[str, Any]) -> dict[str, Any]:
    properties = item.get("properties", {})
    return {
        "id": item.get("id"),
        "collection": item.get("collection"),
        "datetime": properties.get("datetime"),
        "cloud_cover": properties.get("eo:cloud_cover"),
    }
