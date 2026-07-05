from __future__ import annotations

import unittest

from app.utils.geo import GeoValidationError, bbox_from_polygon, sample_demo_aoi, validate_polygon


class GeoTests(unittest.TestCase):
    def test_valid_polygon_passes(self) -> None:
        self.assertEqual(validate_polygon(sample_demo_aoi())["type"], "Polygon")

    def test_open_polygon_fails(self) -> None:
        bad_aoi = {
            "type": "Polygon",
            "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 1]]],
        }
        with self.assertRaises(GeoValidationError):
            validate_polygon(bad_aoi)

    def test_bbox_is_correct(self) -> None:
        self.assertEqual(bbox_from_polygon(sample_demo_aoi()), [72.82, 19.02, 72.85, 19.05])


if __name__ == "__main__":
    unittest.main()

