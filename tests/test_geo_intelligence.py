from __future__ import annotations

import unittest

from app.analytics.accumulation import build_accumulation
from app.analytics.geo_prior import flood_susceptibility, nearest_place, nearest_region
from app.pipeline.analysis import run_asset_risk_analysis
from app.portfolio.models import aoi_from_point


class GeoPriorTests(unittest.TestCase):
    def test_flood_prone_zones_score_higher_than_dry_inland(self) -> None:
        guwahati = flood_susceptibility(26.14, 91.74)["susceptibility"]
        chennai = flood_susceptibility(13.08, 80.27)["susceptibility"]
        leh = flood_susceptibility(34.15, 77.58)["susceptibility"]
        self.assertGreater(guwahati, 0.75)
        self.assertGreater(chennai, 0.75)
        self.assertLess(leh, 0.35)
        self.assertGreater(guwahati, leh)

    def test_susceptibility_is_bounded_and_deterministic(self) -> None:
        first = flood_susceptibility(19.07, 72.88)["susceptibility"]
        second = flood_susceptibility(19.07, 72.88)["susceptibility"]
        self.assertEqual(first, second)
        self.assertGreaterEqual(first, 0.0)
        self.assertLessEqual(first, 1.0)

    def test_named_region_and_place(self) -> None:
        self.assertEqual(nearest_region(26.14, 91.74)["region"], "Brahmaputra Valley")
        self.assertEqual(nearest_place(12.97, 77.59), "Bengaluru area")  # inland → city, not coast

    def test_anywhere_on_earth_gets_a_value(self) -> None:
        for lat, lon in [(51.5, -0.12), (-33.9, 151.2), (40.7, -74.0)]:
            value = flood_susceptibility(lat, lon)["susceptibility"]
            self.assertGreaterEqual(value, 0.0)
            self.assertLessEqual(value, 1.0)


class DemoDifferentiationTests(unittest.TestCase):
    def _score(self, lat: float, lon: float) -> int:
        analysis = run_asset_risk_analysis(
            {"asset_id": "x", "asset_name": "x", "aoi": aoi_from_point(lat, lon, 1.5), "analysis_mode": "demo"}
        )
        return analysis["risk"]["score"]

    def test_demo_scores_vary_by_geography(self) -> None:
        delta = self._score(26.14, 91.74)  # Brahmaputra — should be high/severe
        dry = self._score(34.15, 77.58)  # Leh high desert — should be low
        self.assertGreater(delta, dry + 25)
        self.assertGreaterEqual(delta, 60)
        self.assertLess(dry, 45)

    def test_demo_analysis_carries_geo_context(self) -> None:
        analysis = run_asset_risk_analysis(
            {"asset_id": "x", "asset_name": "x", "aoi": aoi_from_point(22.57, 88.36, 1.5), "analysis_mode": "demo"}
        )
        geo = analysis["geo_context"]
        self.assertIn("Delta", geo["nearest_region"])
        self.assertEqual(analysis["asset"]["latitude"], 22.57)


def _assets() -> list[dict]:
    # Two Mumbai assets (one cluster) + Kolkata + Bengaluru (distinct clusters).
    return [
        {"asset_id": "a", "asset_name": "Mumbai A", "value": 2_000_000, "risk_level": "severe", "latitude": 19.07, "longitude": 72.88, "region": "Mumbai–Konkan Coast"},
        {"asset_id": "b", "asset_name": "Mumbai B", "value": 1_000_000, "risk_level": "high", "latitude": 19.20, "longitude": 72.97, "region": "Mumbai–Konkan Coast"},
        {"asset_id": "c", "asset_name": "Kolkata", "value": 3_000_000, "risk_level": "severe", "latitude": 22.57, "longitude": 88.36, "region": "Ganges–Brahmaputra Delta"},
        {"asset_id": "d", "asset_name": "Bengaluru", "value": 4_000_000, "risk_level": "moderate", "latitude": 12.97, "longitude": 77.59, "region": "Chennai Coast"},
    ]


class AccumulationTests(unittest.TestCase):
    def test_clusters_group_nearby_assets(self) -> None:
        acc = build_accumulation(_assets())
        self.assertTrue(acc["available"])
        self.assertEqual(acc["cluster_count"], 3)  # two Mumbai assets merge
        mumbai = next(c for c in acc["clusters"] if "Mumbai" in c["region"])
        self.assertEqual(mumbai["asset_count"], 2)

    def test_single_event_pml_favours_severe_over_high_value_moderate(self) -> None:
        acc = build_accumulation(_assets())
        # Kolkata (severe, 3M) should outrank Bengaluru (moderate, 4M) on single-event PML.
        self.assertIn("Kolkata", acc["worst_cluster"]["region"])
        self.assertGreater(acc["single_event_pml"], 0)
        self.assertLessEqual(acc["single_event_pml_ratio"], 1.0)

    def test_concentration_index_between_zero_and_one(self) -> None:
        acc = build_accumulation(_assets())
        self.assertGreaterEqual(acc["concentration_index"], 0.0)
        self.assertLessEqual(acc["concentration_index"], 1.0)

    def test_unlocated_assets_degrade_gracefully(self) -> None:
        acc = build_accumulation([{"asset_id": "x", "value": 100, "risk_level": "high"}])
        self.assertFalse(acc["available"])


if __name__ == "__main__":
    unittest.main()
