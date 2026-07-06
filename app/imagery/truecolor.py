from __future__ import annotations

import base64
import io
from typing import Any

import numpy as np

from app.pipeline.live_satellite import LiveSatelliteProcessingError, find_asset_href
from app.utils.geo import GeoJsonPolygon, bbox_from_polygon

VISUAL_ASSET_KEYS = ("visual", "TCI", "tci")


def read_truecolor_rgb(
    item: dict[str, Any],
    aoi: GeoJsonPolygon,
    max_size: int = 512,
) -> np.ndarray:
    """Read the real true-color (TCI) pixels for the AOI from a Sentinel-2 scene.

    Returns an (H, W, 3) uint8 array — the actual satellite photo of the location.
    """
    href = find_asset_href(item, VISUAL_ASSET_KEYS)
    if not href:
        raise LiveSatelliteProcessingError(
            f"Scene {item.get('id')} has no true-color (visual/TCI) asset."
        )

    try:
        import rasterio
        from rasterio.enums import Resampling
        from rasterio.warp import transform_bounds
        from rasterio.windows import from_bounds
    except ModuleNotFoundError as exc:
        raise LiveSatelliteProcessingError("rasterio is required for true-color imagery.") from exc

    bbox = bbox_from_polygon(aoi)
    try:
        with rasterio.open(href) as dataset:
            left, bottom, right, top = transform_bounds(
                "EPSG:4326", dataset.crs, bbox[0], bbox[1], bbox[2], bbox[3], densify_pts=21
            )
            window = from_bounds(left, bottom, right, top, transform=dataset.transform)
            window = window.round_offsets().round_lengths()
            if window.width <= 0 or window.height <= 0:
                raise LiveSatelliteProcessingError("AOI does not overlap the true-color asset.")

            scale = max(window.width / max_size, window.height / max_size, 1)
            rgb = dataset.read(
                [1, 2, 3],
                window=window,
                out_shape=(3, max(1, int(window.height / scale)), max(1, int(window.width / scale))),
                resampling=Resampling.bilinear,
            )
    except LiveSatelliteProcessingError:
        raise
    except Exception as exc:
        raise LiveSatelliteProcessingError(f"Could not read true-color asset: {href}") from exc

    return np.moveaxis(rgb, 0, -1).astype(np.uint8)


def overlay_mask_on_rgb(
    rgb: np.ndarray,
    mask: np.ndarray,
    color: tuple[int, int, int] = (229, 57, 53),
    opacity: float = 0.55,
) -> np.ndarray:
    """Tint masked pixels (e.g. detected flood water) on top of a true-color image."""
    if mask.shape != rgb.shape[:2]:
        mask = _resize_nearest(mask, rgb.shape[:2])
    result = rgb.astype(float).copy()
    tint = np.array(color, dtype=float)
    result[mask] = result[mask] * (1 - opacity) + tint * opacity
    return result.astype(np.uint8)


def draw_asset_marker(rgb: np.ndarray, color: tuple[int, int, int] = (255, 235, 59)) -> np.ndarray:
    """Draw a crosshair at the image centre marking the asset's location.

    Deep-analysis AOIs are buffered boxes around the asset point, so the asset
    sits at the exact centre of every rendered window. The marker is a gapped
    crosshair with a dark outline so it stays visible over water, land, and the
    flood overlay alike, without hiding the pixels underneath the asset itself.
    """
    result = rgb.copy()
    rows, cols = result.shape[:2]
    center_row, center_col = rows // 2, cols // 2
    arm = max(6, min(rows, cols) // 12)  # arm length scales with image size
    gap = max(2, arm // 3)  # keep the asset's own pixels unobscured
    thickness = max(1, min(rows, cols) // 170)

    for offset_low, offset_high in ((gap, arm), (-arm, -gap)):
        lo, hi = center_row + offset_low, center_row + offset_high
        # Dark outline first, bright core on top, for contrast on any background.
        result[lo:hi, center_col - thickness - 1 : center_col + thickness + 2] = (33, 33, 33)
        result[lo:hi, center_col - thickness : center_col + thickness + 1] = color
        lo, hi = center_col + offset_low, center_col + offset_high
        result[center_row - thickness - 1 : center_row + thickness + 2, lo:hi] = (33, 33, 33)
        result[center_row - thickness : center_row + thickness + 1, lo:hi] = color
    return result


def rgb_to_png_data_uri(rgb: np.ndarray) -> str:
    """Encode an RGB array as a base64 PNG data URI for direct embedding in HTML reports."""
    try:
        from PIL import Image
    except ModuleNotFoundError as exc:
        raise LiveSatelliteProcessingError("Pillow is required to encode PNG previews.") from exc

    buffer = io.BytesIO()
    Image.fromarray(rgb).save(buffer, format="PNG", optimize=True)
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def _resize_nearest(mask: np.ndarray, shape: tuple[int, int]) -> np.ndarray:
    rows = (np.arange(shape[0]) * mask.shape[0] / shape[0]).astype(int).clip(0, mask.shape[0] - 1)
    cols = (np.arange(shape[1]) * mask.shape[1] / shape[1]).astype(int).clip(0, mask.shape[1] - 1)
    return mask[np.ix_(rows, cols)]
