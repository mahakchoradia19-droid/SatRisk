from __future__ import annotations

import unittest
from datetime import date

import numpy as np

from app.imagery.indices import masked_mean, masked_ratio, otsu_threshold
from app.imagery.timeseries import _pick_scene_per_period, _trend_stats, render_timeseries_svg
from app.imagery.truecolor import overlay_mask_on_rgb


class OtsuThresholdTests(unittest.TestCase):
    def test_otsu_separates_bimodal_distribution(self) -> None:
        rng = np.random.default_rng(7)
        land = rng.normal(-0.4, 0.05, 4000)
        water = rng.normal(0.5, 0.05, 1000)
        values = np.concatenate([land, water]).reshape(100, 50)
        threshold = otsu_threshold(values)
        # Any threshold between the land mode (-0.4) and water mode (0.5) separates them.
        self.assertGreater(threshold, -0.3)
        self.assertLess(threshold, 0.4)

    def test_otsu_respects_valid_mask(self) -> None:
        values = np.full((50, 50), 0.8)
        values[:25] = -0.5
        mask = np.zeros((50, 50), dtype=bool)
        mask[:25] = True  # only the land half is valid
        self.assertEqual(otsu_threshold(values, mask), 0.0)  # single-class -> degenerate fallback

    def test_otsu_degenerate_input_returns_zero(self) -> None:
        self.assertEqual(otsu_threshold(np.full((4, 4), 0.3)), 0.0)


class MaskedStatsTests(unittest.TestCase):
    def test_masked_mean_ignores_invalid_pixels(self) -> None:
        values = np.array([[1.0, 100.0], [3.0, np.nan]])
        valid = np.array([[True, False], [True, True]])
        self.assertEqual(masked_mean(values, valid), 2.0)

    def test_masked_ratio_uses_valid_denominator(self) -> None:
        binary = np.array([[True, True], [False, False]])
        valid = np.array([[True, True], [True, False]])
        self.assertAlmostEqual(masked_ratio(binary, valid), 2 / 3)


class TrendStatsTests(unittest.TestCase):
    def test_rising_trend_detected(self) -> None:
        stats = _trend_stats([0.1, 0.15, 0.2, 0.25, 0.3])
        self.assertEqual(stats["direction"], "rising")
        self.assertGreater(stats["slope_per_period"], 0)

    def test_anomaly_flagged_when_latest_is_far_from_baseline(self) -> None:
        stats = _trend_stats([0.10, 0.11, 0.09, 0.10, 0.55])
        self.assertTrue(stats["latest_is_anomaly"])
        self.assertGreaterEqual(abs(stats["latest_z_score"]), 2.0)

    def test_stable_series_not_anomalous(self) -> None:
        stats = _trend_stats([0.2, 0.21, 0.19, 0.2, 0.2])
        self.assertEqual(stats["direction"], "stable")
        self.assertFalse(stats["latest_is_anomaly"])


class SceneBucketingTests(unittest.TestCase):
    def _scene(self, day: str, cloud: float) -> dict:
        return {"id": f"scene-{day}-{cloud}", "properties": {"datetime": f"{day}T05:00:00Z", "eo:cloud_cover": cloud}}

    def test_lowest_cloud_scene_wins_each_period(self) -> None:
        scenes = [
            self._scene("2024-01-10", 40.0),
            self._scene("2024-01-20", 5.0),
            self._scene("2024-08-15", 12.0),
            self._scene("2024-08-20", 60.0),
        ]
        chosen = _pick_scene_per_period(scenes, date(2024, 1, 1), date(2024, 12, 31), periods=2)
        self.assertEqual(len(chosen), 2)
        clouds = [scene["properties"]["eo:cloud_cover"] for scene in chosen]
        self.assertEqual(clouds, [5.0, 12.0])


class TimeseriesSvgTests(unittest.TestCase):
    def test_svg_renders_all_three_series(self) -> None:
        history = {
            "points": [
                {"datetime": "2023-01-01T00:00:00Z", "mean_ndwi": -0.2, "mean_ndvi": 0.4, "mean_ndbi": -0.1},
                {"datetime": "2023-06-01T00:00:00Z", "mean_ndwi": -0.1, "mean_ndvi": 0.5, "mean_ndbi": -0.15},
                {"datetime": "2024-01-01T00:00:00Z", "mean_ndwi": 0.1, "mean_ndvi": 0.3, "mean_ndbi": -0.05},
            ]
        }
        svg = render_timeseries_svg(history)
        self.assertIn("<svg", svg)
        self.assertIn("NDWI (water)", svg)
        self.assertIn("2023-01-01", svg)
        self.assertIn("2024-01-01", svg)

    def test_svg_empty_for_insufficient_points(self) -> None:
        self.assertEqual(render_timeseries_svg({"points": []}), "")


class OverlayTests(unittest.TestCase):
    def test_overlay_tints_only_masked_pixels(self) -> None:
        rgb = np.full((10, 10, 3), 100, dtype=np.uint8)
        mask = np.zeros((10, 10), dtype=bool)
        mask[2, 3] = True
        result = overlay_mask_on_rgb(rgb, mask, color=(255, 0, 0), opacity=1.0)
        self.assertEqual(tuple(result[2, 3]), (255, 0, 0))
        self.assertEqual(tuple(result[0, 0]), (100, 100, 100))

    def test_overlay_resizes_mismatched_mask(self) -> None:
        rgb = np.full((20, 20, 3), 100, dtype=np.uint8)
        mask = np.ones((10, 10), dtype=bool)
        result = overlay_mask_on_rgb(rgb, mask, opacity=0.5)
        self.assertEqual(result.shape, (20, 20, 3))
        self.assertNotEqual(tuple(result[0, 0]), (100, 100, 100))


if __name__ == "__main__":
    unittest.main()
