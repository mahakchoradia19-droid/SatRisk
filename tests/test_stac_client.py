from __future__ import annotations

import unittest

from app.satellite.stac_client import build_stac_search_body, summarize_stac_items


class StacClientTests(unittest.TestCase):
    def test_build_stac_search_body_includes_cloud_filter(self) -> None:
        body = build_stac_search_body(
            bbox=[72.82, 19.02, 72.85, 19.05],
            date_range="2024-07-01/2024-07-31",
            collections=["sentinel-2-l2a"],
            cloud_cover_lte=20,
        )

        self.assertEqual(body["collections"], ["sentinel-2-l2a"])
        self.assertEqual(body["query"]["eo:cloud_cover"]["lte"], 20)

    def test_summarize_stac_items_keeps_human_useful_fields(self) -> None:
        summary = summarize_stac_items(
            {
                "features": [
                    {
                        "id": "scene-1",
                        "collection": "sentinel-2-l2a",
                        "properties": {
                            "datetime": "2024-07-10T00:00:00Z",
                            "eo:cloud_cover": 12.5,
                        },
                        "assets": {"B04": {}, "B08": {}},
                    }
                ]
            }
        )

        self.assertEqual(summary[0]["id"], "scene-1")
        self.assertEqual(summary[0]["asset_keys"], ["B04", "B08"])


if __name__ == "__main__":
    unittest.main()

