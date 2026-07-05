from __future__ import annotations

from collections import deque
from typing import Any

import numpy as np

from app.utils.geo import approximate_area_km2_from_cells, grid_cell_polygon


def _neighbors(row: int, col: int, rows: int, cols: int) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    if row > 0:
        out.append((row - 1, col))
    if row < rows - 1:
        out.append((row + 1, col))
    if col > 0:
        out.append((row, col - 1))
    if col < cols - 1:
        out.append((row, col + 1))
    return out


def connected_components(mask: np.ndarray, min_cells: int = 1) -> list[list[tuple[int, int]]]:
    rows, cols = mask.shape
    seen = np.zeros(mask.shape, dtype=bool)
    components: list[list[tuple[int, int]]] = []

    for row in range(rows):
        for col in range(cols):
            if seen[row, col] or not mask[row, col]:
                continue

            queue: deque[tuple[int, int]] = deque([(row, col)])
            seen[row, col] = True
            component: list[tuple[int, int]] = []

            while queue:
                current_row, current_col = queue.popleft()
                component.append((current_row, current_col))

                for next_row, next_col in _neighbors(current_row, current_col, rows, cols):
                    if not seen[next_row, next_col] and mask[next_row, next_col]:
                        seen[next_row, next_col] = True
                        queue.append((next_row, next_col))

            if len(component) >= min_cells:
                components.append(component)

    return components


def mask_to_features(
    mask: np.ndarray,
    bbox: list[float],
    label: str,
    min_cells: int = 1,
) -> list[dict[str, Any]]:
    rows, cols = mask.shape
    features: list[dict[str, Any]] = []

    for index, component in enumerate(connected_components(mask, min_cells=min_cells), start=1):
        component_rows = [cell[0] for cell in component]
        component_cols = [cell[1] for cell in component]
        row_start, row_end = min(component_rows), max(component_rows)
        col_start, col_end = min(component_cols), max(component_cols)
        area_km2 = approximate_area_km2_from_cells(bbox, rows, cols, len(component))

        features.append(
            {
                "type": "Feature",
                "geometry": grid_cell_polygon(bbox, row_start, row_end, col_start, col_end, rows, cols),
                "properties": {
                    "id": f"{label}-{index}",
                    "label": label,
                    "cell_count": len(component),
                    "estimated_area_km2": area_km2,
                },
            }
        )

    return features

