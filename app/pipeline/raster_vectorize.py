from __future__ import annotations

from typing import Any

import numpy as np


def mask_to_geojson_features_with_rasterio(
    mask: np.ndarray,
    transform: Any,
    src_crs: Any,
    min_area_pixels: int = 1,
    label: str = "new-flood-water",
) -> list[dict[str, Any]]:
    try:
        from rasterio.features import shapes
        from rasterio.warp import transform_geom
    except ModuleNotFoundError as exc:
        raise RuntimeError("rasterio is required for GIS-grade raster polygonization.") from exc

    features: list[dict[str, Any]] = []
    mask_uint8 = mask.astype("uint8")

    for index, (geometry, value) in enumerate(
        shapes(mask_uint8, mask=mask_uint8.astype(bool), transform=transform),
        start=1,
    ):
        if int(value) != 1:
            continue

        geometry_wgs84 = transform_geom(src_crs, "EPSG:4326", geometry)

        features.append(
            {
                "type": "Feature",
                "geometry": geometry_wgs84,
                "properties": {
                    "id": f"{label}-{index}",
                    "label": label,
                    "polygonizer": "rasterio.features.shapes",
                    "minimum_area_pixels": min_area_pixels,
                },
            }
        )

    return features
