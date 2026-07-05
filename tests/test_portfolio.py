from __future__ import annotations

import tempfile
import unittest

from app.portfolio.models import (
    PortfolioValidationError,
    aoi_from_point,
    new_portfolio,
    parse_portfolio_csv,
    parse_portfolio_geojson,
)
from app.portfolio.service import diff_snapshots, run_portfolio_analysis, summarize_portfolio
from app.portfolio.store import PortfolioStore
from app.utils.geo import validate_polygon

SAMPLE_CSV = """asset_id,asset_name,latitude,longitude,buffer_km,value,category
wh-001,Mumbai Warehouse,19.03,72.83,1.5,2500000,warehouse
wh-002,Chennai Depot,13.08,80.27,1.0,1200000,depot
"""


class PortfolioModelTests(unittest.TestCase):
    def test_aoi_from_point_builds_valid_closed_polygon(self) -> None:
        aoi = aoi_from_point(19.03, 72.83, buffer_km=1.5)
        validate_polygon(aoi)
        ring = aoi["coordinates"][0]
        self.assertEqual(ring[0], ring[-1])

    def test_parse_csv_builds_assets_with_values(self) -> None:
        assets = parse_portfolio_csv(SAMPLE_CSV)
        self.assertEqual(len(assets), 2)
        self.assertEqual(assets[0].asset_id, "wh-001")
        self.assertEqual(assets[0].value, 2500000.0)
        self.assertEqual(assets[1].category, "depot")

    def test_parse_csv_rejects_missing_columns(self) -> None:
        with self.assertRaises(PortfolioValidationError):
            parse_portfolio_csv("asset_id,asset_name\nx,y\n")

    def test_parse_csv_rejects_duplicate_ids(self) -> None:
        duplicated = SAMPLE_CSV + "wh-001,Duplicate,19.0,72.8,1,0,other\n"
        with self.assertRaises(PortfolioValidationError):
            parse_portfolio_csv(duplicated)

    def test_parse_geojson_accepts_points_and_polygons(self) -> None:
        collection = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "properties": {"asset_id": "p1", "asset_name": "Point Asset", "value": 100},
                    "geometry": {"type": "Point", "coordinates": [72.83, 19.03]},
                },
                {
                    "type": "Feature",
                    "properties": {"asset_id": "p2"},
                    "geometry": aoi_from_point(13.08, 80.27),
                },
            ],
        }
        assets = parse_portfolio_geojson(collection)
        self.assertEqual(len(assets), 2)
        validate_polygon(assets[0].aoi)


class PortfolioServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = PortfolioStore(data_dir=self._tmp.name)
        self.portfolio = new_portfolio(
            name="Test Portfolio",
            org_id="org-test",
            assets=parse_portfolio_csv(SAMPLE_CSV),
        )
        self.store.save(self.portfolio)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_batch_analysis_produces_summary_and_snapshot(self) -> None:
        snapshot = run_portfolio_analysis(self.portfolio, store=self.store)
        self.assertEqual(snapshot["summary"]["asset_count"], 2)
        self.assertEqual(snapshot["summary"]["failed_count"], 0)
        self.assertEqual(snapshot["summary"]["total_value"], 3700000.0)
        self.assertIsNotNone(self.store.latest_snapshot(self.portfolio.portfolio_id))
        for item in snapshot["assets"]:
            self.assertIn(item["risk_level"], {"low", "moderate", "high", "severe"})

    def test_one_bad_asset_does_not_kill_the_batch(self) -> None:
        def flaky(payload):
            if payload["asset_id"] == "wh-001":
                raise ValueError("synthetic failure")
            from app.pipeline.analysis import run_asset_risk_analysis

            return run_asset_risk_analysis(payload)

        snapshot = run_portfolio_analysis(self.portfolio, store=self.store, analysis_func=flaky)
        self.assertEqual(snapshot["summary"]["failed_count"], 1)
        self.assertEqual(snapshot["summary"]["asset_count"], 1)

    def test_store_persists_across_instances(self) -> None:
        reloaded = PortfolioStore(data_dir=self._tmp.name)
        loaded = reloaded.get(self.portfolio.portfolio_id)
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded.name, "Test Portfolio")
        self.assertEqual(len(loaded.assets), 2)

    def test_summary_value_at_risk_counts_high_and_severe(self) -> None:
        results = [
            {"asset_id": "a", "asset_name": "a", "value": 100.0, "risk_score": 90, "risk_level": "severe"},
            {"asset_id": "b", "asset_name": "b", "value": 50.0, "risk_score": 65, "risk_level": "high"},
            {"asset_id": "c", "asset_name": "c", "value": 200.0, "risk_score": 10, "risk_level": "low"},
        ]
        summary = summarize_portfolio(results)
        self.assertEqual(summary["value_at_risk"], 150.0)
        self.assertEqual(summary["risk_level_counts"]["severe"], 1)

    def test_diff_snapshots_detects_score_changes_and_new_assets(self) -> None:
        previous = {"assets": [{"asset_id": "a", "asset_name": "a", "risk_score": 40, "risk_level": "moderate"}]}
        current = {
            "assets": [
                {"asset_id": "a", "asset_name": "a", "risk_score": 70, "risk_level": "high"},
                {"asset_id": "b", "asset_name": "b", "risk_score": 20, "risk_level": "low"},
            ]
        }
        changes = diff_snapshots(previous, current)
        self.assertEqual(len(changes), 2)
        change_types = {change["change_type"] for change in changes}
        self.assertEqual(change_types, {"risk_change", "new_asset"})


if __name__ == "__main__":
    unittest.main()
