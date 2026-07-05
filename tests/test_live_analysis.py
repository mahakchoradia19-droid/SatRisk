from __future__ import annotations

import unittest
from unittest.mock import patch

from app.models.analysis_models import demo_request_payload
from app.pipeline.live_analysis import run_live_sentinel2_analysis
from app.pipeline.live_satellite import LiveSatelliteProcessingError


class LiveAnalysisTests(unittest.TestCase):
    def test_live_analysis_requires_geo_stack_or_real_assets(self) -> None:
        payload = {
            **demo_request_payload(),
            "event_date": "2024-07-15",
            "max_size": 128,
        }
        fake_item = {
            "id": "fake-sentinel-2",
            "collection": "sentinel-2-l2a",
            "properties": {"datetime": "2024-07-15T00:00:00Z", "eo:cloud_cover": 1},
            "assets": {"B03": {"href": "green.tif"}, "B08": {"href": "nir.tif"}},
        }

        with patch("app.pipeline.live_analysis._search_best_item", return_value=fake_item):
            with self.assertRaises((LiveSatelliteProcessingError, RuntimeError, ValueError)):
                run_live_sentinel2_analysis(payload)


if __name__ == "__main__":
    unittest.main()
