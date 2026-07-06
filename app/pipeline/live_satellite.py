from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

import numpy as np

from app.config.settings import get_settings
from app.pipeline.raster_math import normalized_difference
from app.utils.geo import GeoJsonPolygon, bbox_from_polygon

# Cap GDAL's raster block cache before the first rasterio open. GDAL defaults to
# 5% of total RAM; with several scan threads decompressing JP2000 tiles that is
# the largest hidden memory consumer in the whole pipeline. Value is in MB.
# An explicit GDAL_CACHEMAX in the environment wins.
os.environ.setdefault("GDAL_CACHEMAX", str(get_settings().gdal_cache_max_mb))

GREEN_ASSET_KEYS = ("green", "B03", "B3", "SR_B3")
NIR_ASSET_KEYS = ("nir", "nir08", "B08", "B8", "SR_B5")
SAR_ASSET_KEYS = ("vv", "VV", "vh", "VH")


class LiveSatelliteProcessingError(RuntimeError):
    """Raised when live satellite processing cannot be completed."""


@dataclass(frozen=True)
class OpticalWaterIndex:
    item_id: str
    index_name: str
    water_index: np.ndarray
    transform: Any | None = None
    crs: Any | None = None


@dataclass(frozen=True)
class RasterWindow:
    values: np.ndarray
    transform: Any
    crs: Any


def find_asset_href(item: dict[str, Any], possible_keys: tuple[str, ...]) -> str | None:
    assets = item.get("assets", {})
    for key in possible_keys:
        asset = assets.get(key)
        if isinstance(asset, dict) and asset.get("href"):
            return asset["href"]
    return None


def build_ndwi(green_band: np.ndarray, nir_band: np.ndarray) -> np.ndarray:
    return normalized_difference(green_band, nir_band)


def build_sar_backscatter_db(values: np.ndarray) -> np.ndarray:
    safe_values = np.where(values > 0, values, np.nan)
    return 10 * np.log10(safe_values)


def build_sar_water_window_from_stac_item(
    item: dict[str, Any],
    aoi: GeoJsonPolygon,
    polarization: str = "vv",
    max_size: int = 512,
) -> RasterWindow:
    asset_href = find_asset_href(item, (polarization, polarization.upper()))
    if not asset_href:
        raise LiveSatelliteProcessingError(
            f"The STAC item does not expose a recognizable {polarization.upper()} SAR asset."
        )

    raster = read_raster_window(asset_href, aoi=aoi, max_size=max_size)
    return RasterWindow(
        values=build_sar_backscatter_db(raster.values),
        transform=raster.transform,
        crs=raster.crs,
    )


def build_ndwi_from_stac_item(item: dict[str, Any], max_size: int = 512) -> OpticalWaterIndex:
    green_href = find_asset_href(item, GREEN_ASSET_KEYS)
    nir_href = find_asset_href(item, NIR_ASSET_KEYS)
    if not green_href or not nir_href:
        raise LiveSatelliteProcessingError(
            "The STAC item does not expose recognizable green and NIR assets."
        )

    green_band = read_raster_preview(green_href, max_size=max_size)
    nir_band = read_raster_preview(nir_href, max_size=max_size)
    return OpticalWaterIndex(
        item_id=str(item.get("id", "unknown-item")),
        index_name="NDWI",
        water_index=build_ndwi(green_band, nir_band),
    )


def build_ndwi_window_from_stac_item(
    item: dict[str, Any],
    aoi: GeoJsonPolygon,
    max_size: int = 512,
) -> OpticalWaterIndex:
    green_href = find_asset_href(item, GREEN_ASSET_KEYS)
    nir_href = find_asset_href(item, NIR_ASSET_KEYS)
    if not green_href or not nir_href:
        raise LiveSatelliteProcessingError(
            "The STAC item does not expose recognizable green and NIR assets."
        )

    green = read_raster_window(green_href, aoi=aoi, max_size=max_size)
    nir = read_raster_window(nir_href, aoi=aoi, max_size=max_size)

    rows = min(green.values.shape[0], nir.values.shape[0])
    cols = min(green.values.shape[1], nir.values.shape[1])
    ndwi = build_ndwi(green.values[:rows, :cols], nir.values[:rows, :cols])

    return OpticalWaterIndex(
        item_id=str(item.get("id", "unknown-item")),
        index_name="NDWI",
        water_index=ndwi,
        transform=green.transform,
        crs=green.crs,
    )


def read_raster_preview(href: str, max_size: int = 512) -> np.ndarray:
    try:
        import rasterio
    except ModuleNotFoundError as exc:
        raise LiveSatelliteProcessingError(
            "rasterio is not installed. Install the geo extras before processing real imagery."
        ) from exc

    with rasterio.open(href) as dataset:
        scale = max(dataset.width / max_size, dataset.height / max_size, 1)
        out_width = max(1, int(dataset.width / scale))
        out_height = max(1, int(dataset.height / scale))
        return dataset.read(1, out_shape=(out_height, out_width)).astype(float)


def read_raster_window(href: str, aoi: GeoJsonPolygon, max_size: int = 512) -> RasterWindow:
    try:
        import rasterio
        from affine import Affine
        from rasterio.enums import Resampling
        from rasterio.warp import transform_bounds
        from rasterio.windows import from_bounds, transform as window_transform
    except ModuleNotFoundError as exc:
        raise LiveSatelliteProcessingError(
            "rasterio is not installed. Install the geo extras before processing real imagery."
        ) from exc

    bbox = bbox_from_polygon(aoi)
    try:
        with rasterio.open(href) as dataset:
            if dataset.crs is None:
                raise LiveSatelliteProcessingError(f"Raster has no CRS: {href}")

            left, bottom, right, top = transform_bounds(
                "EPSG:4326",
                dataset.crs,
                bbox[0],
                bbox[1],
                bbox[2],
                bbox[3],
                densify_pts=21,
            )
            window = from_bounds(left, bottom, right, top, transform=dataset.transform)
            window = window.round_offsets().round_lengths()

            if window.width <= 0 or window.height <= 0:
                raise LiveSatelliteProcessingError("AOI does not overlap the selected raster asset.")

            scale = max(window.width / max_size, window.height / max_size, 1)
            out_width = max(1, int(window.width / scale))
            out_height = max(1, int(window.height / scale))

            values = dataset.read(
                1,
                window=window,
                out_shape=(out_height, out_width),
                masked=True,
                resampling=Resampling.bilinear,
            )

            base_transform = window_transform(window, dataset.transform)
            scaled_transform = base_transform * Affine.scale(
                window.width / out_width,
                window.height / out_height,
            )

            return RasterWindow(
                values=np.asarray(values.astype("float32").filled(np.nan), dtype=float),
                transform=scaled_transform,
                crs=dataset.crs,
            )
    except Exception as exc:
        if isinstance(exc, LiveSatelliteProcessingError):
            raise
        raise LiveSatelliteProcessingError(f"Could not read raster asset with rasterio: {href}") from exc


def describe_live_processing_requirements() -> dict[str, list[str]]:
    return {
        "python_packages": ["rasterio", "geopandas", "shapely"],
        "satellite_assets": ["Sentinel-2 green band", "Sentinel-2 NIR band"],
        "next_steps": [
            "Search STAC for before and after scenes.",
            "Pick the lowest-cloud optical scenes or use Sentinel-1 when cloudy.",
            "Read the needed assets with rasterio.",
            "Crop and reproject to the AOI.",
            "Run the same flood/vector/risk pipeline used by demo mode.",
        ],
    }
