from __future__ import annotations

import unittest

from app.models.analysis_models import demo_request_payload
from app.pipeline.analysis import run_asset_risk_analysis


class PipelineTests(unittest.TestCase):
    def test_analysis_returns_risk_metrics_and_vectors(self) -> None:
        result = run_asset_risk_analysis(demo_request_payload())

        self.assertIn("risk", result)
        self.assertGreaterEqual(result["risk"]["score"], 0)
        self.assertLessEqual(result["risk"]["score"], 100)
        self.assertIn(result["risk"]["level"], {"low", "moderate", "high", "severe"})
        self.assertGreater(result["metrics"]["new_water_ratio"], 0)
        self.assertGreaterEqual(
            len(result["layers"]["new_flood_water"]["features"]),
            1,
        )
        self.assertIn("current_water_extent", result["layers"])
        self.assertIn("built_up_expansion", result["layers"])
        self.assertIn("vegetation_stress", result["layers"])
        self.assertIn("asset_exposure_zones", result["layers"])
        self.assertGreaterEqual(len(result["layers"]["built_up_expansion"]["features"]), 1)
        self.assertGreaterEqual(len(result["layers"]["vegetation_stress"]["features"]), 1)
        self.assertIn("decision", result)
        self.assertIn("recommended_action", result["decision"])
        self.assertIn("asset_exposure_ratio", result["metrics"])

    def test_threshold_changes_detected_flood_area(self) -> None:
        normal = demo_request_payload()
        strict = demo_request_payload()
        strict["parameters"]["water_threshold"] = 0.65

        normal_result = run_asset_risk_analysis(normal)
        strict_result = run_asset_risk_analysis(strict)

        self.assertGreater(
            normal_result["metrics"]["new_water_ratio"],
            strict_result["metrics"]["new_water_ratio"],
        )

    def test_change_threshold_changes_built_up_vectors(self) -> None:
        normal = demo_request_payload()
        strict = demo_request_payload()
        strict["parameters"]["built_up_threshold"] = 0.62

        normal_result = run_asset_risk_analysis(normal)
        strict_result = run_asset_risk_analysis(strict)

        self.assertGreater(
            normal_result["metrics"]["built_up_expansion_ratio"],
            strict_result["metrics"]["built_up_expansion_ratio"],
        )


if __name__ == "__main__":
    unittest.main()
