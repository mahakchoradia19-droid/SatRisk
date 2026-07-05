from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import numpy as np

from app.imagery.indices import compute_scene_indices, masked_mean
from app.pipeline.live_satellite import LiveSatelliteProcessingError
from app.satellite.planetary_computer import sign_stac_item_if_possible
from app.satellite.stac_client import search_stac_items
from app.utils.geo import GeoJsonPolygon, bbox_from_polygon

SENTINEL2_ARCHIVE_START = date(2015, 7, 1)


def build_history_timeseries(
    aoi: GeoJsonPolygon,
    end_date: date,
    years: int | None = 3,
    samples: int = 8,
    cloud_cover_lte: float = 30.0,
    max_size: int = 96,
    endpoint: str | None = None,
) -> dict[str, Any]:
    """Sample the real Sentinel-2 archive over time and compute index trends for the AOI.

    years=None means the full archive since Sentinel-2 began recording (July 2015).
    One STAC search covers the whole span; scenes are bucketed into equal periods and
    the lowest-cloud scene per period is analyzed, so cost scales with `samples`,
    not with the archive length.
    """
    start_date = SENTINEL2_ARCHIVE_START if years is None else max(
        SENTINEL2_ARCHIVE_START, end_date - timedelta(days=365 * years)
    )
    samples = max(2, min(samples, 24))

    # One search per period: a single archive-wide search gets truncated to the
    # most recent scenes by the STAC API's result limit, which silently drops the
    # early years of the record.
    bbox = bbox_from_polygon(aoi)
    span_days = max(1, (end_date - start_date).days)
    chosen: list[dict[str, Any]] = []
    scenes_found = 0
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
        period_scenes = result.get("features", [])
        scenes_found += len(period_scenes)
        best = _pick_scene_per_period(period_scenes, period_start, period_end, 1)
        chosen.extend(best)
    if not chosen:
        raise LiveSatelliteProcessingError(
            "No usable scenes found in the archive for this AOI and cloud limit."
        )

    points: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    for scene in chosen:
        try:
            indices = compute_scene_indices(sign_stac_item_if_possible(scene), aoi=aoi, max_size=max_size)
            points.append(
                {
                    "scene_id": indices.item_id,
                    "datetime": indices.datetime,
                    "cloud_fraction": indices.cloud_fraction,
                    "mean_ndwi": round(masked_mean(indices.ndwi, indices.valid_mask), 4),
                    "mean_ndvi": round(masked_mean(indices.ndvi, indices.valid_mask), 4),
                    "mean_ndbi": round(masked_mean(indices.ndbi, indices.valid_mask), 4),
                }
            )
        except LiveSatelliteProcessingError as exc:
            errors.append({"scene_id": scene.get("id"), "error": str(exc)})

    if len(points) < 2:
        raise LiveSatelliteProcessingError(
            f"Only {len(points)} archive scenes could be processed; need at least 2 for a trend."
        )
    points.sort(key=lambda point: point["datetime"] or "")

    return {
        "archive_start": start_date.isoformat(),
        "archive_end": end_date.isoformat(),
        "scenes_found": scenes_found,
        "scenes_analyzed": len(points),
        "points": points,
        "trends": {
            "ndwi": _trend_stats([p["mean_ndwi"] for p in points]),
            "ndvi": _trend_stats([p["mean_ndvi"] for p in points]),
            "ndbi": _trend_stats([p["mean_ndbi"] for p in points]),
        },
        "errors": errors,
    }


def _pick_scene_per_period(
    scenes: list[dict[str, Any]],
    start_date: date,
    end_date: date,
    periods: int,
) -> list[dict[str, Any]]:
    """Bucket scenes into equal time periods and keep the lowest-cloud scene of each."""
    span_days = max(1, (end_date - start_date).days)
    buckets: dict[int, dict[str, Any]] = {}
    for scene in scenes:
        stamp = scene.get("properties", {}).get("datetime")
        if not stamp:
            continue
        scene_date = date.fromisoformat(stamp[:10])
        index = min(periods - 1, (scene_date - start_date).days * periods // span_days)
        cloud = scene.get("properties", {}).get("eo:cloud_cover", 100.0)
        current = buckets.get(index)
        if current is None or cloud < current.get("properties", {}).get("eo:cloud_cover", 100.0):
            buckets[index] = scene
    return [buckets[key] for key in sorted(buckets)]


def _trend_stats(values: list[float]) -> dict[str, Any]:
    """Linear trend plus latest-value anomaly (z-score against the historical mean)."""
    array = np.asarray(values, dtype=float)
    x = np.arange(array.size, dtype=float)
    slope = float(np.polyfit(x, array, 1)[0]) if array.size >= 2 else 0.0
    baseline = array[:-1] if array.size > 2 else array
    std = float(baseline.std())
    z_score = float((array[-1] - baseline.mean()) / std) if std > 1e-9 else 0.0
    return {
        "mean": round(float(array.mean()), 4),
        "latest": round(float(array[-1]), 4),
        "slope_per_period": round(slope, 5),
        "direction": "rising" if slope > 0.002 else ("falling" if slope < -0.002 else "stable"),
        "latest_z_score": round(z_score, 2),
        "latest_is_anomaly": abs(z_score) >= 2.0,
    }


def render_timeseries_svg(history: dict[str, Any], width: int = 760, height: int = 240) -> str:
    """Render the index time-series as a self-contained inline SVG chart (no dependencies)."""
    points = history.get("points", [])
    if len(points) < 2:
        return ""

    series = [
        ("NDWI (water)", "#1a73e8", [p["mean_ndwi"] for p in points]),
        ("NDVI (vegetation)", "#1e8e3e", [p["mean_ndvi"] for p in points]),
        ("NDBI (built-up)", "#e8710a", [p["mean_ndbi"] for p in points]),
    ]
    all_values = [value for _, _, values in series for value in values]
    lo, hi = min(all_values), max(all_values)
    pad = max(0.05, (hi - lo) * 0.15)
    lo, hi = lo - pad, hi + pad
    margin_left, margin_bottom, margin_top = 46, 34, 14
    plot_w = width - margin_left - 12
    plot_h = height - margin_top - margin_bottom

    def sx(i: int) -> float:
        return margin_left + i * plot_w / (len(points) - 1)

    def sy(v: float) -> float:
        return margin_top + (hi - v) * plot_h / (hi - lo)

    parts = [
        f'<svg viewBox="0 0 {width} {height}" xmlns="http://www.w3.org/2000/svg" '
        f'font-family="Helvetica,Arial,sans-serif" font-size="10">'
    ]
    for tick in np.linspace(lo, hi, 5):
        y = sy(float(tick))
        parts.append(f'<line x1="{margin_left}" y1="{y:.1f}" x2="{width - 12}" y2="{y:.1f}" stroke="#eee"/>')
        parts.append(f'<text x="{margin_left - 6}" y="{y + 3:.1f}" text-anchor="end" fill="#5f6368">{tick:.2f}</text>')
    for name, color, values in series:
        path = " ".join(f"{'M' if i == 0 else 'L'}{sx(i):.1f},{sy(v):.1f}" for i, v in enumerate(values))
        parts.append(f'<path d="{path}" fill="none" stroke="{color}" stroke-width="2"/>')
        for i, v in enumerate(values):
            parts.append(f'<circle cx="{sx(i):.1f}" cy="{sy(v):.1f}" r="2.6" fill="{color}"/>')
    for i in (0, len(points) - 1):
        stamp = (points[i]["datetime"] or "")[:10]
        anchor = "start" if i == 0 else "end"
        parts.append(
            f'<text x="{sx(i):.1f}" y="{height - 18}" text-anchor="{anchor}" fill="#5f6368">{stamp}</text>'
        )
    legend_x = margin_left
    for name, color, _ in series:
        parts.append(f'<rect x="{legend_x}" y="{height - 11}" width="9" height="9" fill="{color}"/>')
        parts.append(f'<text x="{legend_x + 13}" y="{height - 3}" fill="#202124">{name}</text>')
        legend_x += 150
    parts.append("</svg>")
    return "".join(parts)
