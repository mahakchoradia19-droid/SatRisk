from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.satellite.data_sources import COPERNICUS_DOWNLOAD, COPERNICUS_ODATA, COPERNICUS_STAC
from app.satellite.stac_client import build_stac_search_body, summarize_stac_items
from app.utils.geo import GeoJsonPolygon, bbox_from_polygon

DEFAULT_TOKEN_URL = (
    "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/"
    "protocol/openid-connect/token"
)


@dataclass(frozen=True)
class CopernicusSettings:
    username: str | None
    password: str | None
    client_id: str
    token_url: str
    odata_endpoint: str
    download_endpoint: str
    stac_endpoint: str


class CopernicusError(RuntimeError):
    """Raised when Copernicus auth, search, or download fails."""


def copernicus_settings_from_env() -> CopernicusSettings:
    return CopernicusSettings(
        username=_blank_to_none(os.getenv("COPERNICUS_USERNAME")),
        password=_blank_to_none(os.getenv("COPERNICUS_PASSWORD")),
        client_id=os.getenv("COPERNICUS_CLIENT_ID", "cdse-public"),
        token_url=os.getenv("COPERNICUS_TOKEN_URL", DEFAULT_TOKEN_URL),
        odata_endpoint=os.getenv("COPERNICUS_ODATA_ENDPOINT", COPERNICUS_ODATA),
        download_endpoint=os.getenv("COPERNICUS_DOWNLOAD_ENDPOINT", COPERNICUS_DOWNLOAD),
        stac_endpoint=os.getenv("COPERNICUS_STAC_V1_ENDPOINT", COPERNICUS_STAC),
    )


def copernicus_status() -> dict[str, Any]:
    settings = copernicus_settings_from_env()
    return {
        "configured": bool(settings.username and settings.password),
        "username_present": settings.username is not None,
        "password_present": settings.password is not None,
        "client_id": settings.client_id,
        "token_url": settings.token_url,
        "odata_endpoint": settings.odata_endpoint,
        "download_endpoint": settings.download_endpoint,
        "stac_endpoint": settings.stac_endpoint,
        "message": (
            "Copernicus credentials are configured."
            if settings.username and settings.password
            else "Copernicus public STAC search can run, but OData product downloads need credentials."
        ),
    }


def get_copernicus_access_token(settings: CopernicusSettings | None = None) -> str:
    settings = settings or copernicus_settings_from_env()
    if not settings.username or not settings.password:
        raise CopernicusError(
            "Set COPERNICUS_USERNAME and COPERNICUS_PASSWORD before requesting a Copernicus token."
        )

    form = urllib.parse.urlencode(
        {
            "client_id": settings.client_id,
            "username": settings.username,
            "password": settings.password,
            "grant_type": "password",
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        settings.token_url,
        data=form,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise CopernicusError(f"Copernicus token request failed: HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise CopernicusError(f"Copernicus token request failed: {exc}") from exc

    token = payload.get("access_token")
    if not token:
        raise CopernicusError("Copernicus token response did not include access_token.")
    return str(token)


def search_copernicus_stac(
    bbox: list[float] | None = None,
    aoi: GeoJsonPolygon | None = None,
    date_range: str = "2024-01-01/2024-12-31",
    collections: list[str] | None = None,
    limit: int = 5,
    cloud_cover_lte: float | None = None,
    endpoint: str | None = None,
) -> dict[str, Any]:
    search_bbox = bbox or bbox_from_polygon(aoi or {})
    body = build_stac_search_body(
        bbox=search_bbox,
        date_range=_normalize_stac_datetime(date_range),
        collections=collections or ["sentinel-2-l2a"],
        limit=limit,
        cloud_cover_lte=cloud_cover_lte,
    )
    stac_endpoint = (endpoint or copernicus_settings_from_env().stac_endpoint).rstrip("/")
    request = urllib.request.Request(
        f"{stac_endpoint}/search",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        return {
            "type": "FeatureCollection",
            "features": [],
            "error": f"HTTP {exc.code}: {detail}",
            "endpoint": stac_endpoint,
            "request_body": body,
        }
    except urllib.error.URLError as exc:
        return {
            "type": "FeatureCollection",
            "features": [],
            "error": str(exc),
            "endpoint": stac_endpoint,
            "request_body": body,
        }

    raw["endpoint"] = stac_endpoint
    raw["request_body"] = body
    return raw


def search_copernicus_products(
    bbox: list[float] | None = None,
    aoi: GeoJsonPolygon | None = None,
    date_start: str = "2024-01-01T00:00:00.000Z",
    date_end: str = "2024-12-31T23:59:59.999Z",
    collection_name: str = "SENTINEL-2",
    limit: int = 10,
    token: str | None = None,
    settings: CopernicusSettings | None = None,
) -> dict[str, Any]:
    settings = settings or copernicus_settings_from_env()
    search_bbox = bbox or bbox_from_polygon(aoi or {})
    polygon_wkt = _bbox_to_wkt(search_bbox)
    filters = [
        f"Collection/Name eq '{collection_name}'",
        f"OData.CSC.Intersects(area=geography'SRID=4326;{polygon_wkt}')",
        f"ContentDate/Start ge {date_start}",
        f"ContentDate/Start le {date_end}",
    ]
    query = {
        "$filter": " and ".join(filters),
        "$orderby": "ContentDate/Start desc",
        "$top": str(limit),
    }
    url = f"{settings.odata_endpoint.rstrip('/')}/Products?{urllib.parse.urlencode(query)}"
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    request = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        return {"value": [], "error": f"HTTP {exc.code}: {detail}", "url": url}
    except urllib.error.URLError as exc:
        return {"value": [], "error": str(exc), "url": url}

    raw["url"] = url
    return raw


def summarize_copernicus_products(result: dict[str, Any]) -> list[dict[str, Any]]:
    products = []
    for item in result.get("value", []):
        content_date = item.get("ContentDate") or {}
        products.append(
            {
                "id": item.get("Id"),
                "name": item.get("Name"),
                "collection": (item.get("Collection") or {}).get("Name"),
                "start": content_date.get("Start"),
                "end": content_date.get("End"),
                "size": item.get("ContentLength"),
                "online": item.get("Online"),
            }
        )
    return products


def download_copernicus_product(
    product_id: str,
    output_dir: str | Path = "downloads/copernicus",
    token: str | None = None,
    settings: CopernicusSettings | None = None,
) -> Path:
    settings = settings or copernicus_settings_from_env()
    access_token = token or get_copernicus_access_token(settings)
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    target = output_path / f"{product_id}.zip"

    url = f"{settings.download_endpoint.rstrip('/')}/Products({product_id})/$value"
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {access_token}"})
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            with target.open("wb") as file:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    file.write(chunk)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise CopernicusError(f"Copernicus product download failed: HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise CopernicusError(f"Copernicus product download failed: {exc}") from exc

    return target


def copernicus_stac_response(payload: dict[str, Any]) -> dict[str, Any]:
    result = search_copernicus_stac(
        bbox=payload.get("bbox"),
        aoi=payload.get("aoi"),
        date_range=payload.get("date_range", "2024-01-01/2024-12-31"),
        collections=payload.get("collections"),
        limit=int(payload.get("limit", 5)),
        cloud_cover_lte=payload.get("cloud_cover_lte"),
        endpoint=payload.get("endpoint"),
    )
    return {
        "items": summarize_stac_items(result),
        "raw_count": len(result.get("features", [])),
        "error": result.get("error"),
        "endpoint": result.get("endpoint"),
        "request_body": result.get("request_body"),
    }


def _bbox_to_wkt(bbox: list[float]) -> str:
    left, bottom, right, top = bbox
    return (
        "POLYGON(("
        f"{left} {bottom},"
        f"{right} {bottom},"
        f"{right} {top},"
        f"{left} {top},"
        f"{left} {bottom}"
        "))"
    )


def _normalize_stac_datetime(date_range: str) -> str:
    if "/" not in date_range:
        return _normalize_stac_datetime_part(date_range, end=False)
    start, end = date_range.split("/", 1)
    return (
        f"{_normalize_stac_datetime_part(start, end=False)}/"
        f"{_normalize_stac_datetime_part(end, end=True)}"
    )


def _normalize_stac_datetime_part(value: str, end: bool) -> str:
    value = value.strip()
    if "T" in value or "t" in value or value in {"..", ""}:
        return value
    return f"{value}T{'23:59:59Z' if end else '00:00:00Z'}"


def _blank_to_none(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None
