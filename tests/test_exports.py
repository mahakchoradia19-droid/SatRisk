from __future__ import annotations

import tempfile
import unittest

from app.export.geojson_export import analysis_to_geojson, save_geojson_export
from app.export.geopackage_export import save_geopackage_export
from app.export.qgis_export import make_qgis_project_xml, save_qgis_project
from app.models.analysis_models import demo_request_payload
from app.pipeline.analysis import run_asset_risk_analysis


class ExportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.analysis = run_asset_risk_analysis(demo_request_payload())

    def test_analysis_to_geojson_enriches_features_with_asset_and_risk(self) -> None:
        geojson = analysis_to_geojson(self.analysis)

        self.assertEqual(geojson["type"], "FeatureCollection")
        self.assertGreaterEqual(len(geojson["features"]), 1)
        self.assertEqual(
            geojson["features"][0]["properties"]["asset_id"],
            self.analysis["asset"]["asset_id"],
        )
        self.assertEqual(
            geojson["features"][0]["properties"]["risk_score"],
            self.analysis["risk"]["score"],
        )
        layer_names = {feature["properties"]["layer_name"] for feature in geojson["features"]}
        self.assertIn("new_flood_water", layer_names)
        self.assertIn("built_up_expansion", layer_names)

    def test_geojson_export_writes_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = save_geojson_export(self.analysis, temp_dir)
            self.assertTrue(path.exists())
            self.assertTrue(path.name.endswith(".geojson"))

    def test_qgis_project_contains_geojson_path_and_risk(self) -> None:
        xml = make_qgis_project_xml(self.analysis, "/tmp/flood.geojson")
        self.assertIn("/tmp/flood.geojson", xml)
        self.assertIn("Risk score", xml)

    def test_qgis_export_writes_project_and_geojson(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            paths = save_qgis_project(self.analysis, temp_dir)
            self.assertTrue(paths["geojson_path"].exists())
            self.assertTrue(paths["qgis_project_path"].exists())
            self.assertTrue(paths["qgis_project_path"].name.endswith(".qgs"))

    def test_geopackage_export_writes_file_when_geopandas_is_available(self) -> None:
        try:
            import geopandas  # noqa: F401
        except ModuleNotFoundError:
            self.skipTest("geopandas is not installed")

        with tempfile.TemporaryDirectory() as temp_dir:
            path = save_geopackage_export(self.analysis, temp_dir)
            self.assertTrue(path.exists())
            self.assertTrue(path.name.endswith(".gpkg"))


if __name__ == "__main__":
    unittest.main()
