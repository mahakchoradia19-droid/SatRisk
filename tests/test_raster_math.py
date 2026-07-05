from __future__ import annotations

import unittest

import numpy as np

from app.pipeline.raster_math import keep_components_at_least


class RasterMathTests(unittest.TestCase):
    def test_keep_components_at_least_removes_small_speckles(self) -> None:
        mask = np.array(
            [
                [1, 1, 0, 0],
                [1, 0, 0, 1],
                [0, 0, 0, 0],
            ],
            dtype=bool,
        )

        cleaned = keep_components_at_least(mask, min_cells=3)

        self.assertTrue(cleaned[0, 0])
        self.assertTrue(cleaned[0, 1])
        self.assertTrue(cleaned[1, 0])
        self.assertFalse(cleaned[1, 3])


if __name__ == "__main__":
    unittest.main()

