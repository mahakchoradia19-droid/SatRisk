from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import numpy as np

from app.imagery.indices import compute_scene_indices, otsu_threshold
from app.imagery.timeseries import SENTINEL2_ARCHIVE_START, _pick_scene_per_period
from app.pipeline.live_satellite import LiveSatelliteProcessingError
from app.satellite.planetary_computer import sign_stac_item_if_possible
from app.satellite.stac_client import search_stac_items
from app.utils.geo import GeoJsonPolygon, bbox_from_polygon

# Pixel classification by fraction of cloud-free observations in which it was wet.
PERMANENT_WATER_MIN = 0.75
SEASONAL_WATER_MIN = 0.25
OCCASIONAL_WATER_MIN = 0.05


def build_flood_frequency(
    aoi: GeoJsonPolygon,
    end_date: date,
    years: int | None = None,
    samples: int = 20,
    cloud_cover_lte: float = 40.0,
    max_size: int = 128,
    endpoint: str | None = None,
) -> dict[str, Any]:
    """Build an empirical water-occurrence map from years of real observations.

    This solves the core weakness of single before/after comparisons: a coastal or
    riverside AOI always contains water, and one pair of scenes cannot say whether
    water in the 'after' image is the sea doing what it always does or a flood.
    Observing the same pixels across many years separates:

    - permanent water (wet in >=75% of observations): the sea, rivers, lakes,
    - seasonal water (25-75%): monsoon-driven wetlands, intertidal zones,
    - occasional water (5-25%): genuinely flood-prone land,
    - dry land (<5%).

    The asset-level output is an *empirical* flood history: how many of the last N
    years show flooding on land pixels, which is the ground truth an annual flood
    probability estimate should start from.
    """
    start_date = SENTINEL2_ARCHIVE_START if years is None else max(
        SENTINEL2_ARCHIVE_START, end_date - timedelta(days=365 * years)
    )
    samples = max(6, min(samples, 40))
    bbox = bbox_from_polygon(aoi)
    span_days = max(1, (end_date - start_date).days)

    observations: list[dict[str, Any]] = []
    wet_stack: list[np.ndarray] = []
    valid_stack: list[np.ndarray] = []

    for period in range(samples):
        period_start = start_date + timedelta(days=span_days * period // samples)
        period_end = start_date + timedelta(days=span_days * (period + 1) // samples)
        result = search_stac_items(
            bbox=bbox,
            date_range=f"{period_start.isoformat()}/{period_end.isoformat()}",
            collections=["sentinel-2-l2a"],
            limit=20,
            cloud_cover_lte=cloud_cover_lte,
            endpoint=endpoint,
        )
        best = _pick_scene_per_period(result.get("features", []), period_start, period_end, 1)
        if not best:
            continue
        try:
            indices = compute_scene_indices(sign_stac_item_if_possible(best[0]), aoi=aoi, max_size=max_size)
        except LiveSatelliteProcessingError:
            continue
        threshold = min(max(otsu_threshold(indices.ndwi, indices.valid_mask), -0.05), 0.35)
        wet = (indices.ndwi >= threshold) & indices.valid_mask
        observations.append(
            {
                "scene_id": indices.item_id,
                "datetime": indices.datetime,
                "cloud_fraction": indices.cloud_fraction,
                "wet_fraction": round(float(wet.sum()) / max(1, int(indices.valid_mask.sum())), 4),
            }
        )
        wet_stack.append(wet)
        valid_stack.append(indices.valid_mask)

    if len(wet_stack) < 4:
        raise LiveSatelliteProcessingError(
            f"Only {len(wet_stack)} usable archive observations; need at least 4 for a frequency map."
        )

    rows = min(mask.shape[0] for mask in wet_stack)
    cols = min(mask.shape[1] for mask in wet_stack)
    wet_counts = np.zeros((rows, cols), dtype=float)
    obs_counts = np.zeros((rows, cols), dtype=float)
    for wet, valid in zip(wet_stack, valid_stack):
        wet_counts += wet[:rows, :cols]
        obs_counts += valid[:rows, :cols]

    observed = obs_counts >= max(3, len(wet_stack) * 0.3)
    with np.errstate(divide="ignore", invalid="ignore"):
        occurrence = np.where(observed, wet_counts / np.maximum(obs_counts, 1), np.nan)

    permanent = observed & (occurrence >= PERMANENT_WATER_MIN)
    seasonal = observed & (occurrence >= SEASONAL_WATER_MIN) & ~permanent
    occasional = observed & (occurrence >= OCCASIONAL_WATER_MIN) & ~permanent & ~seasonal
    land = observed & ~permanent

    observed_count = max(1, int(observed.sum()))
    land_count = max(1, int(land.sum()))

    flood_years = _flood_years(observations, permanent, wet_stack, valid_stack, rows, cols)
    years_observed = sorted({obs["datetime"][:4] for obs in observations if obs.get("datetime")})
    annual_probability = round(len(flood_years) / len(years_observed), 3) if years_observed else 0.0

    return {
        "observations": observations,
        "observation_count": len(observations),
        "archive_start": start_date.isoformat(),
        "archive_end": end_date.isoformat(),
        "years_observed": years_observed,
        "pixel_classification": {
            "permanent_water_fraction": round(float(permanent.sum()) / observed_count, 4),
            "seasonal_water_fraction": round(float(seasonal.sum()) / observed_count, 4),
            "occasional_water_fraction": round(float(occasional.sum()) / observed_count, 4),
            "dry_land_fraction": round(
                float((land & ~seasonal & ~occasional).sum()) / observed_count, 4
            ),
        },
        "land_flood_prone_fraction": round(float((seasonal | occasional).sum()) / land_count, 4),
        "flood_years": sorted(flood_years),
        "empirical_annual_flood_probability": annual_probability,
        "occurrence_map": occurrence,  # numpy; stripped before serialization
        "permanent_water_mask": permanent,  # numpy; stripped before serialization
    }


def frequency_for_response(frequency: dict[str, Any]) -> dict[str, Any]:
    """Drop numpy arrays so the frequency block is JSON-serializable."""
    return {
        key: value
        for key, value in frequency.items()
        if key not in {"occurrence_map", "permanent_water_mask"}
    }


def render_occurrence_heatmap(
    occurrence: np.ndarray,
    permanent: np.ndarray,
    base_rgb: np.ndarray | None = None,
) -> np.ndarray:
    """Render the water-occurrence map as an RGB heatmap, optionally over true color.

    Permanent water is deep blue; flood-prone land ramps yellow -> orange -> red by
    how often it has been observed wet.
    """
    rows, cols = occurrence.shape
    if base_rgb is not None:
        from app.imagery.truecolor import _resize_nearest

        canvas = np.stack(
            [_resize_nearest(base_rgb[:, :, channel], (rows, cols)) for channel in range(3)], axis=-1
        ).astype(float)
    else:
        canvas = np.full((rows, cols, 3), 235.0)

    occ = np.nan_to_num(occurrence, nan=0.0)
    flood_prone = (occ >= OCCASIONAL_WATER_MIN) & ~permanent
    intensity = np.clip(occ / PERMANENT_WATER_MIN, 0.0, 1.0)

    # Yellow (rare) -> red (frequent) ramp on flood-prone land.
    ramp = np.zeros_like(canvas)
    ramp[..., 0] = 255
    ramp[..., 1] = 220 * (1 - intensity)
    alpha = np.where(flood_prone, 0.35 + 0.45 * intensity, 0.0)[..., None]
    canvas = canvas * (1 - alpha) + ramp * alpha

    canvas[permanent] = canvas[permanent] * 0.25 + np.array([21.0, 101.0, 192.0]) * 0.75
    return canvas.astype(np.uint8)


def _flood_years(
    observations: list[dict[str, Any]],
    permanent: np.ndarray,
    wet_stack: list[np.ndarray],
    valid_stack: list[np.ndarray],
    rows: int,
    cols: int,
) -> set[str]:
    """Years in which any observation shows meaningful wetness on non-permanent land."""
    flood_years: set[str] = set()
    for obs, wet, valid in zip(observations, wet_stack, valid_stack):
        stamp = obs.get("datetime")
        if not stamp:
            continue
        land_valid = valid[:rows, :cols] & ~permanent
        land_count = int(land_valid.sum())
        if land_count == 0:
            continue
        flood_ratio = float((wet[:rows, :cols] & land_valid).sum()) / land_count
        obs["land_flood_ratio"] = round(flood_ratio, 4)
        if flood_ratio >= 0.02:
            flood_years.add(stamp[:4])
    return flood_years
