from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from app.satellite.data_sources import DEFAULT_COLLECTIONS, default_stac_endpoint


def build_stac_search_body(
    bbox: list[float],
    date_range: str,
    collections: list[str] | None = None,
    limit: int = 5,
    cloud_cover_lte: float | None = None,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "bbox": bbox,
        "datetime": date_range,
        "collections": collections or [DEFAULT_COLLECTIONS["sentinel_2"]],
        "limit": limit,
    }

    if cloud_cover_lte is not None:
        body["query"] = {"eo:cloud_cover": {"lte": cloud_cover_lte}}

    return body


def search_stac_items(
    bbox: list[float],
    date_range: str,
    collections: list[str] | None = None,
    limit: int = 5,
    cloud_cover_lte: float | None = None,
    endpoint: str | None = None,
    bearer_token: str | None = None,
    timeout_seconds: int = 20,
) -> dict[str, Any]:
    stac_endpoint = (endpoint or default_stac_endpoint()).rstrip("/")
    body = build_stac_search_body(
        bbox=bbox,
        date_range=date_range,
        collections=collections,
        limit=limit,
        cloud_cover_lte=cloud_cover_lte,
    )

    request = urllib.request.Request(
        url=f"{stac_endpoint}/search",
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            **({"Authorization": f"Bearer {bearer_token}"} if bearer_token else {}),
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.URLError as error:
        return {
            "type": "FeatureCollection",
            "features": [],
            "error": str(error),
            "request_body": body,
            "endpoint": stac_endpoint,
        }


def summarize_stac_items(search_result: dict[str, Any]) -> list[dict[str, Any]]:
    items = []
    for feature in search_result.get("features", []):
        properties = feature.get("properties", {})
        assets = feature.get("assets", {})
        items.append(
            {
                "id": feature.get("id"),
                "collection": feature.get("collection"),
                "datetime": properties.get("datetime"),
                "cloud_cover": properties.get("eo:cloud_cover"),
                "asset_keys": sorted(assets.keys()),
            }
        )
    return items

