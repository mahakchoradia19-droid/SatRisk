from __future__ import annotations

from datetime import date
import unittest

from app.satellite.scene_planner import choose_lowest_cloud_scene, make_scene_search_plan
from app.utils.geo import sample_demo_aoi


class ScenePlannerTests(unittest.TestCase):
    def test_make_scene_search_plan_creates_four_before_after_searches(self) -> None:
        plans = make_scene_search_plan(sample_demo_aoi(), event_date=date(2024, 7, 15))

        self.assertEqual(len(plans), 4)
        names = [plan.name for plan in plans]
        self.assertEqual(
            names,
            ["before_sentinel_1", "after_sentinel_1", "before_sentinel_2", "after_sentinel_2"],
        )
        self.assertEqual(plans[0].request_body["datetime"], "2024-06-15/2024-07-14")
        self.assertEqual(plans[1].request_body["datetime"], "2024-07-15/2024-07-25")
        self.assertEqual(plans[2].request_body["query"]["eo:cloud_cover"]["lte"], 80)

    def test_choose_lowest_cloud_scene(self) -> None:
        scene = choose_lowest_cloud_scene(
            [
                {"id": "cloudy", "properties": {"eo:cloud_cover": 60}},
                {"id": "clear", "properties": {"eo:cloud_cover": 5}},
            ]
        )
        self.assertEqual(scene["id"], "clear")


if __name__ == "__main__":
    unittest.main()
