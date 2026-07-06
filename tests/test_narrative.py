from __future__ import annotations

import unittest

from app.reports.narrative import (
    REPORT_SECTIONS,
    _compose_local_narrative,
    _narrative_prompt,
    analysis_brief,
    build_narrative_report,
)


def _full_analysis() -> dict:
    return {
        "asset": {"asset_id": "wh-01", "asset_name": "Riverside Warehouse"},
        "event_date": "2024-07-15",
        "risk": {
            "score": 71,
            "level": "high",
            "main_reasons": ["Flooded in 7 of 10 observed years", "40% of site near sea level"],
        },
        "findings": [
            {"title": "Observed flood history", "detail": "Land flooding detected in 7 years."},
        ],
        "metrics": {
            "new_water_ratio": 0.031,
            "water_before_ratio": 0.4,
            "water_after_ratio": 0.45,
            "usable_pixel_ratio": 0.88,
        },
        "scenes": {"before": {"datetime": "2024-06-20T05:10:00Z"}, "after": {"datetime": "2024-07-25T05:10:00Z"}},
        "flood_frequency": {
            "observation_count": 16,
            "years_observed": ["2016", "2017", "2018", "2019", "2020", "2021", "2022", "2023", "2024", "2025"],
            "flood_years": ["2017", "2018", "2019", "2020", "2021", "2022", "2024"],
            "empirical_annual_flood_probability": 0.7,
            "pixel_classification": {"permanent_water_fraction": 0.3},
            "land_flood_prone_fraction": 0.12,
            "archive_start": "2015-06-27",
            "archive_end": "2024-07-15",
        },
        "terrain": {
            "elevation_m": {"min": 0, "mean": 4, "max": 18},
            "near_sea_level_fraction": 0.4,
            "low_lying_fraction": 0.3,
            "mean_slope_percent": 0.8,
            "drainage_assessment": "Flat, near sea level; water pools and drains slowly.",
        },
        "financial": {
            "asset_value": 2_500_000,
            "expected_annual_loss": 239_000,
            "probable_maximum_loss": 850_000,
            "premium_indication_annual": 358_500,
            "ten_year_expected_loss": 2_390_000,
            "loss_to_value_ratio": 0.0956,
            "damage_ratio_per_event": 0.137,
            "assumptions": ["Annual flood probability 70.0% from observed record."],
        },
    }


class AnalysisBriefTests(unittest.TestCase):
    def test_brief_extracts_facts_and_drops_images(self) -> None:
        analysis = _full_analysis()
        analysis["imagery"] = {"before_image": "data:image/png;base64,AAAA" * 1000}
        brief = analysis_brief(analysis)
        self.assertEqual(brief["risk_level"], "high")
        self.assertEqual(brief["flood_history"]["empirical_annual_flood_probability"], 0.7)
        self.assertNotIn("base64", str(brief))  # image payloads never reach the prompt

    def test_prompt_contains_rules_sections_and_evidence(self) -> None:
        prompt = _narrative_prompt(analysis_brief(_full_analysis()))
        self.assertIn("1800 to 3000 words", prompt)
        self.assertIn("Do not invent", prompt)
        for section in REPORT_SECTIONS:
            self.assertIn(section, prompt)
        self.assertIn("Riverside Warehouse", prompt)


class LocalComposerTests(unittest.TestCase):
    def test_full_analysis_yields_long_grounded_report(self) -> None:
        text = _compose_local_narrative(analysis_brief(_full_analysis()))
        words = len(text.split())
        self.assertGreaterEqual(words, 1500)
        for section in REPORT_SECTIONS:
            self.assertIn(f"## {section}", text)
        # Facts, not placeholders.
        self.assertIn("Riverside Warehouse", text)
        self.assertIn("70%", text)
        self.assertIn("239,000", text)
        self.assertIn("7", text)

    def test_sparse_analysis_states_missing_data_instead_of_inventing(self) -> None:
        text = _compose_local_narrative(
            analysis_brief({"asset": {"asset_id": "x", "asset_name": "Bare Site"}, "risk": {"score": 20, "level": "low"}})
        )
        self.assertIn("could not be assembled", text)
        self.assertIn("No asset value was supplied", text)
        self.assertIn("## Recommendation", text)

    def test_low_risk_reads_reassuring(self) -> None:
        analysis = _full_analysis()
        analysis["risk"] = {"score": 12, "level": "low", "main_reasons": []}
        analysis["flood_frequency"]["flood_years"] = []
        analysis["flood_frequency"]["empirical_annual_flood_probability"] = 0.0
        text = _compose_local_narrative(analysis_brief(analysis))
        self.assertIn("no satellite-derived reason", text)


class BuildNarrativeTests(unittest.TestCase):
    def test_without_api_key_uses_local_composer(self) -> None:
        report = build_narrative_report(_full_analysis())
        self.assertEqual(report["generator"], "local-composer")
        self.assertEqual(report["quality_tier"], "offline")
        self.assertGreaterEqual(report["word_count"], 1500)
        self.assertTrue(report["report_markdown"].startswith("# Flood risk narrative report"))

    def test_legend_is_explained_in_the_writeup(self) -> None:
        analysis = _full_analysis()
        analysis["imagery"] = {
            "legend": [{"marking": "Yellow crosshair", "meaning": "asset location"}],
            "before_scene_id": "S2A_X",
            "after_scene_id": "S2B_Y",
        }
        report = build_narrative_report(analysis)
        text = report["report_markdown"]
        self.assertIn("yellow crosshair", text.lower())
        self.assertIn("permanent water", text.lower())


class AssetMarkerTests(unittest.TestCase):
    def test_marker_draws_crosshair_without_touching_center(self) -> None:
        import numpy as np

        from app.imagery.truecolor import draw_asset_marker

        rgb = np.zeros((120, 120, 3), dtype=np.uint8)
        marked = draw_asset_marker(rgb)
        self.assertFalse((marked == rgb).all())  # something was drawn
        center = marked[60, 60]
        self.assertTrue((center == 0).all())  # the asset's own pixel stays visible
        # Bright core pixels exist above the gap on the vertical arm.
        self.assertTrue((marked[65:68, 60] != 0).any())
        # Original image is untouched (copy semantics).
        self.assertTrue((rgb == 0).all())


if __name__ == "__main__":
    unittest.main()
