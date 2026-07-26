from __future__ import annotations

import unittest

from app.pipeline.risk import calculate_risk_score

# The metric keys each pipeline actually puts in its `metrics` dict. Keep these
# in step with the pipelines - the point of the tests below is that the scoring
# model gets exercised with the real schemas instead of a hand-written one.
LIVE_OPTICAL_METRICS = ("current_water_ratio", "new_water_ratio")
LIVE_SAR_METRICS = ("current_water_ratio", "new_water_ratio")
DEEP_METRICS = (
    "current_water_ratio",
    "new_water_ratio",
    "low_elevation_overlap",
    "built_up_overlap",
    "road_exposure",
    "built_up_expansion_ratio",
    "vegetation_stress_ratio",
    "asset_exposure_ratio",
)

# Well above every cap in _METRIC_CAPS, so each signal normalises to 1.0.
SATURATED = 0.99


def saturate(metric_names):
    return {name: SATURATED for name in metric_names}


class RiskTests(unittest.TestCase):
    def test_asset_risk_uses_saturation_curve_not_raw_grid_percent_only(self) -> None:
        risk = calculate_risk_score(
            {
                "current_water_ratio": 0.15,
                "new_water_ratio": 0.14,
                "low_elevation_overlap": 0.03,
                "built_up_overlap": 0.05,
                "road_exposure": 0.07,
            }
        )

        self.assertGreaterEqual(risk.score, 50)
        self.assertIn(risk.level, {"moderate", "high", "severe"})


class EveryPipelineCanReachSevere(unittest.TestCase):
    """A site that is completely under water has to read as severe.

    This is the regression that mattered. The live endpoints only produce the two
    water metrics, and the old scorer counted the six it never received as zero.
    That capped them at 42/100 - below the 60 needed for "high" - so the flagship
    endpoint of a flood-risk product could not report a flood.
    """

    def test_live_optical_can_reach_severe(self) -> None:
        risk = calculate_risk_score(saturate(LIVE_OPTICAL_METRICS))
        self.assertEqual(risk.level, "severe", f"scored {risk.score}")

    def test_live_sar_can_reach_severe(self) -> None:
        risk = calculate_risk_score(saturate(LIVE_SAR_METRICS))
        self.assertEqual(risk.level, "severe", f"scored {risk.score}")

    def test_deep_pipeline_can_reach_severe(self) -> None:
        risk = calculate_risk_score(saturate(DEEP_METRICS))
        self.assertEqual(risk.level, "severe", f"scored {risk.score}")

    def test_every_sensitivity_can_reach_severe_on_water_only(self) -> None:
        for sensitivity in ("careful", "balanced", "aggressive"):
            with self.subTest(sensitivity=sensitivity):
                risk = calculate_risk_score(saturate(LIVE_OPTICAL_METRICS), sensitivity)
                self.assertEqual(risk.level, "severe", f"scored {risk.score}")


class CoverageIsReported(unittest.TestCase):
    def test_water_only_run_reports_partial_coverage(self) -> None:
        risk = calculate_risk_score(saturate(LIVE_OPTICAL_METRICS))

        # 13 + 29 of 100 points of balanced weight.
        self.assertAlmostEqual(risk.coverage, 0.42, places=2)
        self.assertIn("low_elevation_overlap", risk.unmeasured)
        self.assertIn("asset_exposure_ratio", risk.unmeasured)

    def test_full_metric_set_reports_full_coverage(self) -> None:
        risk = calculate_risk_score(saturate(DEEP_METRICS))

        self.assertEqual(risk.coverage, 1.0)
        self.assertEqual(risk.unmeasured, ())

    def test_a_measured_zero_still_counts_as_measured(self) -> None:
        # Passing 0.0 means "we looked and there was none", which has to drag the
        # score down. Omitting the key means "we could not look", which must not.
        measured_zero = calculate_risk_score(
            {"current_water_ratio": SATURATED, "new_water_ratio": 0.0}
        )
        not_measured = calculate_risk_score({"current_water_ratio": SATURATED})

        self.assertLess(measured_zero.score, not_measured.score)
        self.assertNotIn("new_water_ratio", measured_zero.unmeasured)
        self.assertIn("new_water_ratio", not_measured.unmeasured)


class DegenerateInput(unittest.TestCase):
    def test_no_metrics_scores_zero_rather_than_dividing_by_zero(self) -> None:
        risk = calculate_risk_score({})

        self.assertEqual(risk.score, 0)
        self.assertEqual(risk.level, "low")
        self.assertEqual(risk.coverage, 0.0)

    def test_unknown_sensitivity_falls_back_to_balanced(self) -> None:
        unknown = calculate_risk_score(saturate(DEEP_METRICS), "nonsense")
        balanced = calculate_risk_score(saturate(DEEP_METRICS), "balanced")

        self.assertEqual(unknown.score, balanced.score)

    def test_scores_stay_inside_zero_to_one_hundred(self) -> None:
        risk = calculate_risk_score({name: 99.0 for name in DEEP_METRICS})

        self.assertLessEqual(risk.score, 100)
        self.assertGreaterEqual(risk.score, 0)


if __name__ == "__main__":
    unittest.main()
