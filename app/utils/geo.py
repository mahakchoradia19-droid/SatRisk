from __future__ import annotations

import hashlib
from typing import Any

GeoJsonPolygon = dict[str, Any]


class GeoValidationError(ValueError):
    """Raised when a user sends an AOI that is not a simple GeoJSON polygon."""


def validate_polygon(aoi: GeoJsonPolygon) -> GeoJsonPolygon:
    if not isinstance(aoi, dict):
        raise GeoValidationError("AOI must be a GeoJSON Polygon object.")

    if aoi.get("type") != "Polygon":
        raise GeoValidationError("AOI type must be Polygon.")

    coordinates = aoi.get("coordinates")
    if not isinstance(coordinates, list) or not coordinates:
        raise GeoValidationError("AOI coordinates must contain one outer ring.")

    outer_ring = coordinates[0]
    if not isinstance(outer_ring, list) or len(outer_ring) < 4:
        raise GeoValidationError("AOI outer ring must contain at least four points.")

    for point in outer_ring:
        if not isinstance(point, list | tuple) or len(point) != 2:
            raise GeoValidationError("Every AOI point must be [longitude, latitude].")
        lon, lat = point
        if not isinstance(lon, int | float) or not isinstance(lat, int | float):
            raise GeoValidationError("AOI coordinates must be numbers.")
        if lon < -180 or lon > 180 or lat < -90 or lat > 90:
            raise GeoValidationError("AOI coordinates are outside valid longitude/latitude bounds.")

    if outer_ring[0] != outer_ring[-1]:
        raise GeoValidationError("AOI polygon ring must be closed. First and last point should match.")

    return aoi


def bbox_from_polygon(aoi: GeoJsonPolygon) -> list[float]:
    ring = validate_polygon(aoi)["coordinates"][0]
    lons = [point[0] for point in ring]
    lats = [point[1] for point in ring]
    min_lon, max_lon = min(lons), max(lons)
    min_lat, max_lat = min(lats), max(lats)

    # Keep tiny demo polygons visible in the raster grid.
    if max_lon - min_lon < 0.002:
        pad = (0.002 - (max_lon - min_lon)) / 2
        min_lon -= pad
        max_lon += pad
    if max_lat - min_lat < 0.002:
        pad = (0.002 - (max_lat - min_lat)) / 2
        min_lat -= pad
        max_lat += pad

    return [min_lon, min_lat, max_lon, max_lat]


def centroid_from_polygon(aoi: GeoJsonPolygon) -> tuple[float, float]:
    ring = validate_polygon(aoi)["coordinates"][0][:-1]
    lon = sum(point[0] for point in ring) / len(ring)
    lat = sum(point[1] for point in ring) / len(ring)
    return lon, lat


def stable_seed_from_aoi(aoi: GeoJsonPolygon) -> int:
    ring = validate_polygon(aoi)["coordinates"][0]
    text = ";".join(f"{lon:.6f},{lat:.6f}" for lon, lat in ring)
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return int(digest[:8], 16)


def grid_cell_polygon(
    bbox: list[float],
    row_start: int,
    row_end: int,
    col_start: int,
    col_end: int,
    rows: int,
    cols: int,
) -> GeoJsonPolygon:
    min_lon, min_lat, max_lon, max_lat = bbox
    lon_step = (max_lon - min_lon) / cols
    lat_step = (max_lat - min_lat) / rows

    left = min_lon + col_start * lon_step
    right = min_lon + (col_end + 1) * lon_step
    top = max_lat - row_start * lat_step
    bottom = max_lat - (row_end + 1) * lat_step

    return {
        "type": "Polygon",
        "coordinates": [
            [
                [left, bottom],
                [right, bottom],
                [right, top],
                [left, top],
                [left, bottom],
            ]
        ],
    }


def approximate_area_km2_from_cells(
    bbox: list[float],
    rows: int,
    cols: int,
    cell_count: int,
) -> float:
    min_lon, min_lat, max_lon, max_lat = bbox
    center_lat = (min_lat + max_lat) / 2
    km_per_degree_lat = 111.32
    km_per_degree_lon = 111.32 * max(0.1, abs(__import__("math").cos(__import__("math").radians(center_lat))))

    width_km = abs(max_lon - min_lon) * km_per_degree_lon
    height_km = abs(max_lat - min_lat) * km_per_degree_lat
    grid_area = width_km * height_km
    return round(grid_area * (cell_count / (rows * cols)), 4)


def feature_collection(features: list[dict[str, Any]]) -> dict[str, Any]:
    return {"type": "FeatureCollection", "features": features}


def sample_demo_aoi() -> GeoJsonPolygon:
    return {
        "type": "Polygon",
        "coordinates": [
            [
                [72.8200, 19.0200],
                [72.8500, 19.0200],
                [72.8500, 19.0500],
                [72.8200, 19.0500],
                [72.8200, 19.0200],
            ]
        ],
    }

