from __future__ import annotations

import numpy as np


def normalized_difference(first_band: np.ndarray, second_band: np.ndarray) -> np.ndarray:
    numerator = first_band.astype(float) - second_band.astype(float)
    denominator = first_band.astype(float) + second_band.astype(float)
    return np.divide(numerator, denominator, out=np.zeros_like(numerator), where=denominator != 0)


def classify_water(water_index: np.ndarray, threshold: float) -> np.ndarray:
    return water_index >= threshold


def remove_lonely_pixels(mask: np.ndarray, minimum_neighbors: int = 2) -> np.ndarray:
    padded = np.pad(mask.astype(int), 1, mode="constant")
    neighbor_count = np.zeros(mask.shape, dtype=int)
    for row_shift in range(3):
        for col_shift in range(3):
            if row_shift == 1 and col_shift == 1:
                continue
            neighbor_count += padded[
                row_shift : row_shift + mask.shape[0],
                col_shift : col_shift + mask.shape[1],
            ]
    return mask & (neighbor_count >= minimum_neighbors)


def close_small_gaps(mask: np.ndarray, minimum_neighbors: int = 5) -> np.ndarray:
    padded = np.pad(mask.astype(int), 1, mode="constant")
    neighbor_count = np.zeros(mask.shape, dtype=int)
    for row_shift in range(3):
        for col_shift in range(3):
            neighbor_count += padded[
                row_shift : row_shift + mask.shape[0],
                col_shift : col_shift + mask.shape[1],
            ]
    return mask | (neighbor_count >= minimum_neighbors)


def clean_binary_mask(mask: np.ndarray) -> np.ndarray:
    cleaned = remove_lonely_pixels(mask)
    return close_small_gaps(cleaned)


def keep_components_at_least(mask: np.ndarray, min_cells: int) -> np.ndarray:
    if min_cells <= 1:
        return mask

    rows, cols = mask.shape
    seen = np.zeros(mask.shape, dtype=bool)
    kept = np.zeros(mask.shape, dtype=bool)

    for row in range(rows):
        for col in range(cols):
            if seen[row, col] or not mask[row, col]:
                continue

            stack = [(row, col)]
            seen[row, col] = True
            component: list[tuple[int, int]] = []

            while stack:
                current_row, current_col = stack.pop()
                component.append((current_row, current_col))
                for next_row, next_col in _four_neighbors(current_row, current_col, rows, cols):
                    if not seen[next_row, next_col] and mask[next_row, next_col]:
                        seen[next_row, next_col] = True
                        stack.append((next_row, next_col))

            if len(component) >= min_cells:
                for kept_row, kept_col in component:
                    kept[kept_row, kept_col] = True

    return kept


def _four_neighbors(row: int, col: int, rows: int, cols: int) -> list[tuple[int, int]]:
    neighbors: list[tuple[int, int]] = []
    if row > 0:
        neighbors.append((row - 1, col))
    if row < rows - 1:
        neighbors.append((row + 1, col))
    if col > 0:
        neighbors.append((row, col - 1))
    if col < cols - 1:
        neighbors.append((row, col + 1))
    return neighbors


def mask_ratio(mask: np.ndarray) -> float:
    if mask.size == 0:
        return 0.0
    return round(float(mask.sum() / mask.size), 4)


def mean_inside_mask(values: np.ndarray, mask: np.ndarray) -> float:
    if mask.sum() == 0:
        return 0.0
    return round(float(values[mask].mean()), 4)
