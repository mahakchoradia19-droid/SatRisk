from __future__ import annotations

from typing import Any

import numpy as np

from app.pipeline.live_satellite import (
    LiveSatelliteProcessingError,
    find_asset_href,
    read_raster_window,
)
from app.satellite.planetary_computer import sign_stac_item_if_possible
from app.satellite.stac_client import search_stac_items
from app.utils.geo import GeoJsonPolygon, bbox_from_polygon

DEM_COLLECTION = "cop-dem-glo-30"
# Copernicus DEM items carry a fixed acquisition date; the range just needs to bracket it.
DEM_DATE_RANGE = "2010-01-01/2024-12-31"


def analyze_terrain(
    aoi: GeoJsonPolygon,
    max_size: int = 128,
    endpoint: str | None = None,
) -> dict[str, Any]:
    """Analyze real elevation for the AOI from the Copernicus 30m global DEM.

    Answers the questions a flood underwriter actually asks about terrain:
    how low does this site sit, how flat is it (does water drain away or pool),
    and what fraction of it is in low pockets where water collects.
    """
    elevation = _read_dem_window(aoi, max_size=max_size, endpoint=endpoint)
    finite = elevation[np.isfinite(elevation)]
    if finite.size < 16:
        raise LiveSatelliteProcessingError("DEM window contains too few valid elevation pixels.")

    mean_elevation = float(finite.mean())
    min_elevation = float(finite.min())
    max_elevation = float(finite.max())

    # Low-lying: below the AOI's own 25th percentile AND within 3m of the local
    # minimum — pockets relative to their surroundings, where runoff collects.
    p25 = float(np.percentile(finite, 25))
    low_lying_mask = np.isfinite(elevation) & (elevation <= p25) & (elevation <= min_elevation + 3.0)
    low_lying_fraction = float(low_lying_mask.sum()) / finite.size

    # Slope from elevation gradients; 30m pixel spacing. Flat terrain drains poorly.
    grad_y, grad_x = np.gradient(np.nan_to_num(elevation, nan=mean_elevation), 30.0)
    slope_percent = np.hypot(grad_x, grad_y) * 100.0
    mean_slope = float(slope_percent[np.isfinite(elevation)].mean())
    flat_fraction = float((slope_percent[np.isfinite(elevation)] < 1.0).sum()) / finite.size

    near_sea_level_fraction = float((finite <= 2.0).sum()) / finite.size

    return {
        "source": "Copernicus GLO-30 digital elevation model (30m)",
        "elevation_m": {
            "min": round(min_elevation, 1),
            "mean": round(mean_elevation, 1),
            "max": round(max_elevation, 1),
            "p25": round(p25, 1),
        },
        "low_lying_fraction": round(low_lying_fraction, 4),
        "near_sea_level_fraction": round(near_sea_level_fraction, 4),
        "mean_slope_percent": round(mean_slope, 2),
        "flat_terrain_fraction": round(flat_fraction, 4),
        "drainage_assessment": _drainage_assessment(mean_slope, flat_fraction, near_sea_level_fraction),
        "low_lying_mask": low_lying_mask,  # stripped before serialization; used for overlap metrics
    }


def terrain_for_response(terrain: dict[str, Any]) -> dict[str, Any]:
    """Drop the numpy mask so the terrain block is JSON-serializable."""
    return {key: value for key, value in terrain.items() if key != "low_lying_mask"}


def _drainage_assessment(mean_slope: float, flat_fraction: float, near_sea_level: float) -> str:
    if near_sea_level > 0.3:
        return (
            "A large share of the site sits within 2m of sea level; drainage depends on "
            "engineered systems and is vulnerable to tidal locking during heavy rain."
        )
    if mean_slope < 1.0 and flat_fraction > 0.6:
        return "Terrain is predominantly flat; rainwater will pool rather than run off."
    if mean_slope < 3.0:
        return "Gently sloped terrain with moderate natural drainage."
    return "Sloped terrain; water drains quickly but downslope areas receive the runoff."


def _read_dem_window(aoi: GeoJsonPolygon, max_size: int, endpoint: str | None) -> np.ndarray:
    result = search_stac_items(
        bbox=bbox_from_polygon(aoi),
        date_range=DEM_DATE_RANGE,
        collections=[DEM_COLLECTION],
        limit=4,
        endpoint=endpoint,
    )
    items = result.get("features", [])
    if not items:
        raise LiveSatelliteProcessingError(
            f"No Copernicus DEM tile found for this AOI (error: {result.get('error')})."
        )
    # An AOI can straddle DEM tiles; mosaic by taking the elementwise max of
    # per-tile windows (tiles are nodata outside their footprint).
    windows: list[np.ndarray] = []
    for item in items:
        signed = sign_stac_item_if_possible(item)
        href = find_asset_href(signed, ("data",))
        if not href:
            continue
        try:
            windows.append(read_raster_window(href, aoi=aoi, max_size=max_size).values)
        except LiveSatelliteProcessingError:
            continue
    if not windows:
        raise LiveSatelliteProcessingError("Could not read any DEM tile for this AOI.")
    rows = min(w.shape[0] for w in windows)
    cols = min(w.shape[1] for w in windows)
    stack = np.stack([w[:rows, :cols] for w in windows])
    return np.nanmax(stack, axis=0) if len(windows) > 1 else stack[0]
