from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from app.pipeline.live_satellite import (
    LiveSatelliteProcessingError,
    RasterWindow,
    find_asset_href,
    read_raster_window,
)
from app.utils.geo import GeoJsonPolygon

# Sentinel-2 L2A asset keys as exposed by Planetary Computer / Copernicus STAC.
BAND_KEYS = {
    "green": ("green", "B03", "B3"),
    "red": ("red", "B04", "B4"),
    "nir": ("nir", "nir08", "B08", "B8"),
    "swir16": ("swir16", "B11"),
    "scl": ("SCL", "scl"),
}

# Sentinel-2 scene classification (SCL) values that mean the pixel is unusable.
SCL_INVALID = (0, 1)  # no data, saturated/defective
SCL_CLOUD = (3, 8, 9, 10, 11)  # cloud shadow, cloud medium/high prob, cirrus, snow


@dataclass(frozen=True)
class SceneIndices:
    """Cloud-masked spectral indices for one Sentinel-2 scene windowed to an AOI."""

    item_id: str
    datetime: str | None
    ndwi: np.ndarray  # water: (green - nir) / (green + nir)
    ndvi: np.ndarray  # vegetation: (nir - red) / (nir + red)
    ndbi: np.ndarray  # built-up: (swir - nir) / (swir + nir)
    valid_mask: np.ndarray  # True where the pixel is cloud-free and has data
    cloud_fraction: float
    transform: Any
    crs: Any


def compute_scene_indices(
    item: dict[str, Any],
    aoi: GeoJsonPolygon,
    max_size: int = 256,
) -> SceneIndices:
    """Read real Sentinel-2 bands for the AOI and compute cloud-masked NDWI/NDVI/NDBI."""
    windows: dict[str, RasterWindow] = {}
    for band in ("green", "red", "nir", "swir16"):
        href = find_asset_href(item, BAND_KEYS[band])
        if not href:
            raise LiveSatelliteProcessingError(f"Scene {item.get('id')} has no {band} asset.")
        windows[band] = read_raster_window(href, aoi=aoi, max_size=max_size)

    rows = min(window.values.shape[0] for window in windows.values())
    cols = min(window.values.shape[1] for window in windows.values())
    green = windows["green"].values[:rows, :cols]
    red = windows["red"].values[:rows, :cols]
    nir = windows["nir"].values[:rows, :cols]
    swir = windows["swir16"].values[:rows, :cols]

    valid = np.isfinite(green) & np.isfinite(red) & np.isfinite(nir) & np.isfinite(swir)

    # Cloud mask from the scene classification layer when available; 20m SCL is
    # resampled onto the same grid by the windowed read.
    scl_href = find_asset_href(item, BAND_KEYS["scl"])
    if scl_href:
        try:
            scl = read_raster_window(scl_href, aoi=aoi, max_size=max_size).values[:rows, :cols]
            scl_rounded = np.round(np.nan_to_num(scl, nan=0.0))
            bad = np.isin(scl_rounded, SCL_INVALID + SCL_CLOUD)
            valid &= ~bad
        except LiveSatelliteProcessingError:
            pass  # keep going with radiometric validity only

    return SceneIndices(
        item_id=str(item.get("id", "unknown")),
        datetime=item.get("properties", {}).get("datetime"),
        ndwi=_normalized_difference(green, nir),
        ndvi=_normalized_difference(nir, red),
        ndbi=_normalized_difference(swir, nir),
        valid_mask=valid,
        cloud_fraction=round(1.0 - (float(valid.sum()) / valid.size if valid.size else 0.0), 4),
        transform=windows["green"].transform,
        crs=windows["green"].crs,
    )


def otsu_threshold(values: np.ndarray, valid_mask: np.ndarray | None = None, bins: int = 256) -> float:
    """Adaptive threshold that maximizes between-class variance (Otsu's method).

    Used instead of a fixed NDWI cutoff so water detection adapts to each scene's
    atmospheric conditions and sensor calibration.
    """
    data = values[valid_mask] if valid_mask is not None else values
    data = data[np.isfinite(data)]
    if data.size < 64 or float(data.max()) == float(data.min()):
        return 0.0  # degenerate scene: fall back to the NDWI zero-crossing

    histogram, edges = np.histogram(data, bins=bins)
    centers = (edges[:-1] + edges[1:]) / 2
    weight_bg = np.cumsum(histogram)
    weight_fg = weight_bg[-1] - weight_bg
    cumulative = np.cumsum(histogram * centers)
    mean_bg = np.divide(cumulative, weight_bg, out=np.zeros_like(cumulative), where=weight_bg > 0)
    mean_fg = np.divide(
        cumulative[-1] - cumulative, weight_fg, out=np.zeros_like(cumulative), where=weight_fg > 0
    )
    between_variance = weight_bg[:-1] * weight_fg[:-1] * (mean_bg[:-1] - mean_fg[:-1]) ** 2
    return float(centers[int(np.argmax(between_variance))])


def masked_mean(values: np.ndarray, valid_mask: np.ndarray) -> float:
    selected = values[valid_mask & np.isfinite(values)]
    return float(selected.mean()) if selected.size else 0.0


def masked_ratio(binary: np.ndarray, valid_mask: np.ndarray) -> float:
    valid_count = int(valid_mask.sum())
    return float((binary & valid_mask).sum()) / valid_count if valid_count else 0.0


def _normalized_difference(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    denominator = a + b
    with np.errstate(divide="ignore", invalid="ignore"):
        result = (a - b) / denominator
    return np.where(np.abs(denominator) < 1e-9, 0.0, result)
