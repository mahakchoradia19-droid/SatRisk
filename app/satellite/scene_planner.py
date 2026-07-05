from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from app.satellite.data_sources import DEFAULT_COLLECTIONS
from app.satellite.stac_client import build_stac_search_body
from app.utils.geo import GeoJsonPolygon, bbox_from_polygon


@dataclass(frozen=True)
class SceneSearchPlan:
    name: str
    purpose: str
    request_body: dict[str, Any]


def make_scene_search_plan(
    aoi: GeoJsonPolygon,
    event_date: date,
    days_before: int = 30,
    days_after: int = 10,
    limit: int = 8,
    sentinel2_cloud_cover_lte: float = 80,
) -> list[SceneSearchPlan]:
    bbox = bbox_from_polygon(aoi)
    before_range = _date_range(event_date - timedelta(days=days_before), event_date - timedelta(days=1))
    after_range = _date_range(event_date, event_date + timedelta(days=days_after))

    return [
        SceneSearchPlan(
            name="before_sentinel_1",
            purpose="Find radar scenes before the event. Useful when optical imagery is cloudy.",
            request_body=build_stac_search_body(
                bbox=bbox,
                date_range=before_range,
                collections=[DEFAULT_COLLECTIONS["sentinel_1"]],
                limit=limit,
            ),
        ),
        SceneSearchPlan(
            name="after_sentinel_1",
            purpose="Find radar scenes after the event for flood/change detection.",
            request_body=build_stac_search_body(
                bbox=bbox,
                date_range=after_range,
                collections=[DEFAULT_COLLECTIONS["sentinel_1"]],
                limit=limit,
            ),
        ),
        SceneSearchPlan(
            name="before_sentinel_2",
            purpose="Find optical scenes before the event for water, vegetation, and built-up context.",
            request_body=build_stac_search_body(
                bbox=bbox,
                date_range=before_range,
                collections=[DEFAULT_COLLECTIONS["sentinel_2"]],
                limit=limit,
                cloud_cover_lte=sentinel2_cloud_cover_lte,
            ),
        ),
        SceneSearchPlan(
            name="after_sentinel_2",
            purpose="Find optical scenes after the event, only when cloud cover is usable.",
            request_body=build_stac_search_body(
                bbox=bbox,
                date_range=after_range,
                collections=[DEFAULT_COLLECTIONS["sentinel_2"]],
                limit=limit,
                cloud_cover_lte=sentinel2_cloud_cover_lte,
            ),
        ),
    ]


def choose_lowest_cloud_scene(items: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not items:
        return None

    def cloud_cover(item: dict[str, Any]) -> float:
        value = item.get("properties", {}).get("eo:cloud_cover")
        return float(value) if value is not None else 999.0

    return sorted(items, key=cloud_cover)[0]


def scene_plan_to_dict(plan: SceneSearchPlan) -> dict[str, Any]:
    return {
        "name": plan.name,
        "purpose": plan.purpose,
        "request_body": plan.request_body,
    }


def _date_range(start: date, end: date) -> str:
    return f"{start.isoformat()}/{end.isoformat()}"
