from __future__ import annotations

import unittest

import numpy as np

from app.analytics.financial import estimate_flood_financials
from app.analytics.flood_frequency import render_occurrence_heatmap
from app.analytics.terrain import _drainage_assessment
from app.pipeline.deep_analysis import (
    _blend_risk_with_history,
    _build_findings,
    _clamp_water_threshold,
)


class FinancialModelTests(unittest.TestCase):
    def test_expected_annual_loss_scales_with_probability_and_value(self) -> None:
        low = estimate_flood_financials(1_000_000, 0.1, "moderate")
        high = estimate_flood_financials(1_000_000, 0.5, "moderate")
        self.assertAlmostEqual(high["expected_annual_loss"], low["expected_annual_loss"] * 5, places=2)

    def test_terrain_penalties_raise_damage_ratio(self) -> None:
        flat_coastal = {
            "low_lying_fraction": 0.5,
            "near_sea_level_fraction": 0.5,
            "flat_terrain_fraction": 0.8,
        }
        with_terrain = estimate_flood_financials(1_000_000, 0.2, "high", terrain=flat_coastal)
        without = estimate_flood_financials(1_000_000, 0.2, "high")
        self.assertGreater(with_terrain["damage_ratio_per_event"], without["damage_ratio_per_event"])
        self.assertGreater(with_terrain["expected_annual_loss"], without["expected_annual_loss"])

    def test_damage_ratio_is_capped(self) -> None:
        result = estimate_flood_financials(
            1_000_000,
            1.0,
            "severe",
            terrain={"low_lying_fraction": 1.0, "near_sea_level_fraction": 1.0, "flat_terrain_fraction": 1.0},
            category="warehouse",
        )
        self.assertLessEqual(result["damage_ratio_per_event"], 0.85)
        self.assertLessEqual(result["probable_maximum_loss"], 850_000)

    def test_assumptions_are_returned_for_audit(self) -> None:
        result = estimate_flood_financials(500_000, 0.25, "high", category="warehouse")
        self.assertGreaterEqual(len(result["assumptions"]), 5)
        self.assertIn("25", "".join(result["assumptions"]))  # probability appears

    def test_small_flood_extent_moderates_damage(self) -> None:
        wide = estimate_flood_financials(1_000_000, 0.5, "high", flood_extent=0.6)
        narrow = estimate_flood_financials(1_000_000, 0.5, "high", flood_extent=0.05)
        self.assertLess(narrow["damage_ratio_per_event"], wide["damage_ratio_per_event"])
        self.assertIn("Severity scaled", "".join(narrow["assumptions"]))

    def test_zero_value_asset_produces_zero_losses(self) -> None:
        result = estimate_flood_financials(0, 0.5, "severe")
        self.assertEqual(result["expected_annual_loss"], 0.0)
        self.assertEqual(result["loss_to_value_ratio"], 0.0)


class OccurrenceHeatmapTests(unittest.TestCase):
    def test_heatmap_colors_permanent_blue_and_floodprone_warm(self) -> None:
        occurrence = np.array([[0.9, 0.4], [0.1, 0.0]])
        permanent = np.array([[True, False], [False, False]])
        heatmap = render_occurrence_heatmap(occurrence, permanent)
        blue = heatmap[0, 0]
        self.assertGreater(int(blue[2]), int(blue[0]))  # permanent water: blue dominates
        warm = heatmap[0, 1]
        self.assertGreater(int(warm[0]), int(warm[2]))  # seasonal land: red dominates
        dry = heatmap[1, 1]
        self.assertTrue(np.all(dry == dry[0]))  # untouched background stays neutral gray

    def test_heatmap_overlays_on_base_image(self) -> None:
        occurrence = np.full((4, 4), 0.5)
        permanent = np.zeros((4, 4), dtype=bool)
        base = np.full((8, 8, 3), 100, dtype=np.uint8)
        heatmap = render_occurrence_heatmap(occurrence, permanent, base_rgb=base)
        self.assertEqual(heatmap.shape, (4, 4, 3))


class TerrainAssessmentTests(unittest.TestCase):
    def test_coastal_site_flagged_for_tidal_locking(self) -> None:
        text = _drainage_assessment(mean_slope=0.5, flat_fraction=0.9, near_sea_level=0.6)
        self.assertIn("sea level", text)

    def test_flat_inland_site_flagged_for_pooling(self) -> None:
        text = _drainage_assessment(mean_slope=0.5, flat_fraction=0.8, near_sea_level=0.0)
        self.assertIn("pool", text)

    def test_sloped_site_drains(self) -> None:
        text = _drainage_assessment(mean_slope=5.0, flat_fraction=0.1, near_sea_level=0.0)
        self.assertIn("drains quickly", text)


class ThresholdClampTests(unittest.TestCase):
    def test_clamp_bounds(self) -> None:
        self.assertEqual(_clamp_water_threshold(-0.5), -0.05)
        self.assertEqual(_clamp_water_threshold(0.9), 0.35)
        self.assertEqual(_clamp_water_threshold(0.1), 0.1)


class RiskHistoryBlendTests(unittest.TestCase):
    def test_quiet_event_window_floored_by_flood_history(self) -> None:
        score, level, reasons = _blend_risk_with_history(
            20,
            ["quiet window"],
            {
                "empirical_annual_flood_probability": 0.9,
                "land_flood_prone_fraction": 0.11,
                "flood_years": ["2020"] * 9,
                "years_observed": ["y"] * 10,
            },
        )
        self.assertGreaterEqual(score, 60)
        self.assertIn(level, {"high", "severe"})
        self.assertIn("flooded in 9 of 10", reasons[0])

    def test_no_history_leaves_event_score_untouched(self) -> None:
        score, level, reasons = _blend_risk_with_history(20, ["r"], {})
        self.assertEqual((score, level), (20, "low"))
        self.assertEqual(reasons, ["r"])

    def test_high_event_score_not_reduced_by_calm_history(self) -> None:
        score, _, _ = _blend_risk_with_history(
            85,
            [],
            {
                "empirical_annual_flood_probability": 0.1,
                "land_flood_prone_fraction": 0.0,
                "flood_years": [],
                "years_observed": ["y"] * 5,
            },
        )
        self.assertEqual(score, 85)


class FindingsNarrativeTests(unittest.TestCase):
    def _frequency(self) -> dict:
        return {
            "observation_count": 16,
            "years_observed": ["2016", "2018", "2020", "2022", "2024"],
            "flood_years": ["2020", "2022"],
            "empirical_annual_flood_probability": 0.4,
            "pixel_classification": {"permanent_water_fraction": 0.3},
            "land_flood_prone_fraction": 0.12,
        }

    def test_findings_cover_history_terrain_and_money(self) -> None:
        findings = _build_findings(
            metrics={"new_water_ratio": 0.02, "low_elevation_overlap": 0.01, "usable_pixel_ratio": 0.9},
            terrain={"elevation_m": {"min": 1, "mean": 5, "max": 20}, "near_sea_level_fraction": 0.4,
                     "low_lying_fraction": 0.3, "drainage_assessment": "Flat."},
            frequency=self._frequency(),
            financial={"asset_value": 1_000_000, "expected_annual_loss": 20_000,
                       "loss_to_value_ratio": 0.02, "probable_maximum_loss": 150_000,
                       "premium_indication_annual": 30_000},
            risk_level="high",
        )
        titles = [finding["title"] for finding in findings]
        self.assertIn("Observed flood history", titles)
        self.assertIn("Terrain exposure", titles)
        self.assertIn("What this means in money", titles)
        history = next(f for f in findings if f["title"] == "Observed flood history")
        self.assertIn("40%", history["detail"])
        self.assertIn("2020, 2022", history["detail"])

    def test_no_new_water_is_stated_explicitly(self) -> None:
        findings = _build_findings(
            metrics={"new_water_ratio": 0.0, "usable_pixel_ratio": 0.9},
            terrain={}, frequency={}, financial={}, risk_level="low",
        )
        titles = [finding["title"] for finding in findings]
        self.assertIn("No significant new flooding in this event window", titles)

    def test_low_data_quality_gets_caveat(self) -> None:
        findings = _build_findings(
            metrics={"new_water_ratio": 0.0, "usable_pixel_ratio": 0.1},
            terrain={}, frequency={}, financial={}, risk_level="low",
        )
        self.assertIn("Data quality caveat", [finding["title"] for finding in findings])


if __name__ == "__main__":
    unittest.main()
