from __future__ import annotations

import unittest

import numpy as np

from app.pipeline.live_satellite import build_ndwi, build_sar_backscatter_db, find_asset_href


class LiveSatelliteTests(unittest.TestCase):
    def test_find_asset_href_uses_aliases(self) -> None:
        item = {"assets": {"B03": {"href": "green.tif"}, "B08": {"href": "nir.tif"}}}
        self.assertEqual(find_asset_href(item, ("green", "B03")), "green.tif")

    def test_build_ndwi_uses_green_and_nir_difference(self) -> None:
        green = np.array([[0.6, 0.2]])
        nir = np.array([[0.2, 0.4]])

        ndwi = build_ndwi(green, nir)

        self.assertAlmostEqual(float(ndwi[0, 0]), 0.5)
        self.assertAlmostEqual(float(ndwi[0, 1]), -0.3333333333)

    def test_build_sar_backscatter_db_converts_linear_power(self) -> None:
        values = np.array([[1.0, 0.01]])

        db = build_sar_backscatter_db(values)

        self.assertAlmostEqual(float(db[0, 0]), 0.0)
        self.assertAlmostEqual(float(db[0, 1]), -20.0)


if __name__ == "__main__":
    unittest.main()
