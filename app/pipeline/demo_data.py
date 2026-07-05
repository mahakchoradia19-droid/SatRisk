from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from app.utils.geo import GeoJsonPolygon, bbox_from_polygon, stable_seed_from_aoi


@dataclass(frozen=True)
class DemoRasterBundle:
    bbox: list[float]
    before_water_index: np.ndarray
    after_water_index: np.ndarray
    elevation_risk: np.ndarray
    before_built_up_index: np.ndarray
    after_built_up_index: np.ndarray
    built_up_index: np.ndarray
    before_vegetation_index: np.ndarray
    after_vegetation_index: np.ndarray
    road_access_risk: np.ndarray
    rainfall_anomaly: np.ndarray


def _gaussian(x_grid: np.ndarray, y_grid: np.ndarray, x0: float, y0: float, spread: float) -> np.ndarray:
    distance = ((x_grid - x0) ** 2 + (y_grid - y0) ** 2) / max(spread, 0.001)
    return np.exp(-distance)


def make_demo_rasters(aoi: GeoJsonPolygon, grid_size: int = 72) -> DemoRasterBundle:
    bbox = bbox_from_polygon(aoi)
    seed = stable_seed_from_aoi(aoi)
    rng = np.random.default_rng(seed)

    axis = np.linspace(0, 1, grid_size)
    x_grid, y_grid = np.meshgrid(axis, axis)

    river = _gaussian(x_grid, y_grid, 0.18, 0.55, 0.010)
    pond = _gaussian(x_grid, y_grid, 0.72, 0.72, 0.016)
    old_water_noise = rng.normal(0, 0.035, size=(grid_size, grid_size))
    before_water = np.clip(0.18 + 0.54 * river + 0.28 * pond + old_water_noise, 0, 1)

    lowland = np.clip(1.0 - y_grid + 0.14 * np.sin(10 * x_grid), 0, 1)
    storm_water = _gaussian(x_grid, y_grid, 0.53, 0.42, 0.035)
    drainage_backflow = _gaussian(x_grid, y_grid, 0.36, 0.48, 0.018)
    after_noise = rng.normal(0, 0.025, size=(grid_size, grid_size))
    after_water = np.clip(
        before_water
        + 0.58 * storm_water
        + 0.34 * drainage_backflow
        + 0.12 * lowland
        + after_noise,
        0,
        1,
    )

    built_core = _gaussian(x_grid, y_grid, 0.58, 0.55, 0.030)
    industrial_edge = _gaussian(x_grid, y_grid, 0.76, 0.35, 0.018)
    construction_front = _gaussian(x_grid, y_grid, 0.68, 0.47, 0.015)
    built_noise = rng.normal(0, 0.018, size=(grid_size, grid_size))
    before_built_up = np.clip(0.10 + 0.58 * built_core + 0.28 * industrial_edge + built_noise, 0, 1)
    after_built_up = np.clip(
        before_built_up + 0.42 * construction_front + 0.18 * _gaussian(x_grid, y_grid, 0.46, 0.64, 0.020),
        0,
        1,
    )

    green_belt = _gaussian(x_grid, y_grid, 0.34, 0.75, 0.035)
    wetland_edge = _gaussian(x_grid, y_grid, 0.24, 0.44, 0.026)
    vegetation_noise = rng.normal(0, 0.022, size=(grid_size, grid_size))
    before_vegetation = np.clip(
        0.58
        + 0.35 * green_belt
        + 0.18 * wetland_edge
        - 0.52 * before_built_up
        - 0.25 * before_water
        + vegetation_noise,
        0,
        1,
    )
    vegetation_loss = 0.34 * storm_water + 0.24 * drainage_backflow + 0.22 * construction_front
    after_vegetation = np.clip(before_vegetation - vegetation_loss + rng.normal(0, 0.015, size=(grid_size, grid_size)), 0, 1)

    road_line = np.abs(y_grid - (0.34 + 0.18 * np.sin(5 * x_grid)))
    road_access_risk = np.clip(1 - road_line / 0.22, 0, 1)

    rainfall_anomaly = np.clip(0.28 + 0.52 * storm_water + 0.34 * drainage_backflow + 0.16 * lowland, 0, 1)

    return DemoRasterBundle(
        bbox=bbox,
        before_water_index=before_water,
        after_water_index=after_water,
        elevation_risk=lowland,
        before_built_up_index=before_built_up,
        after_built_up_index=after_built_up,
        built_up_index=after_built_up,
        before_vegetation_index=before_vegetation,
        after_vegetation_index=after_vegetation,
        road_access_risk=road_access_risk,
        rainfall_anomaly=rainfall_anomaly,
    )
