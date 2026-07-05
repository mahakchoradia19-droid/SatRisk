from __future__ import annotations

import unittest

from app.pipeline.risk import calculate_risk_score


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


if __name__ == "__main__":
    unittest.main()
