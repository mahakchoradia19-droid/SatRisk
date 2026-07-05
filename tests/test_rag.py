from __future__ import annotations

import unittest

from app.rag.simple_rag import LocalEvidenceSearch, explain_risk


class RagTests(unittest.TestCase):
    def test_local_evidence_search_returns_matching_docs(self) -> None:
        results = LocalEvidenceSearch().search("road access flood disruption")
        titles = [result.title for result in results]
        self.assertIn("Road access matters", titles)

    def test_explanation_is_plain_english(self) -> None:
        explanation = explain_risk(
            asset_name="Test Warehouse",
            risk_level="high",
            risk_score=71,
            metrics={
                "current_water_ratio": 0.2,
                "new_water_ratio": 0.1,
                "low_elevation_overlap": 0.12,
                "built_up_overlap": 0.04,
                "road_exposure": 0.09,
                "built_up_expansion_ratio": 0.03,
                "vegetation_stress_ratio": 0.05,
                "asset_exposure_ratio": 0.06,
            },
            reasons=["new flood water was detected"],
        )
        self.assertIn("Test Warehouse", explanation["summary"])
        self.assertGreaterEqual(len(explanation["plain_english_bullets"]), 8)


if __name__ == "__main__":
    unittest.main()
