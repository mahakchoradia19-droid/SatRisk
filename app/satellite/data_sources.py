from __future__ import annotations

import os

PLANETARY_COMPUTER_STAC = "https://planetarycomputer.microsoft.com/api/stac/v1"
COPERNICUS_STAC = "https://stac.dataspace.copernicus.eu/v1"
COPERNICUS_ODATA = "https://catalogue.dataspace.copernicus.eu/odata/v1"
COPERNICUS_DOWNLOAD = "https://download.dataspace.copernicus.eu/odata/v1"

DEFAULT_COLLECTIONS = {
    "sentinel_1": "sentinel-1-rtc",
    "sentinel_2": "sentinel-2-l2a",
    "landsat": "landsat-c2-l2",
}


def default_stac_endpoint() -> str:
    return os.getenv("DEFAULT_STAC_ENDPOINT", PLANETARY_COMPUTER_STAC).rstrip("/")


def data_source_summary() -> list[dict[str, str]]:
    return [
        {
            "name": "Microsoft Planetary Computer STAC",
            "kind": "open STAC catalog",
            "endpoint": PLANETARY_COMPUTER_STAC,
            "best_for": "Sentinel and Landsat discovery with a friendly public STAC API.",
        },
        {
            "name": "Copernicus Data Space STAC",
            "kind": "official Copernicus STAC catalog",
            "endpoint": COPERNICUS_STAC,
            "best_for": "Sentinel-1 and Sentinel-2 product search from the European Copernicus ecosystem.",
        },
        {
            "name": "Copernicus Data Space OData",
            "kind": "official Copernicus product API",
            "endpoint": COPERNICUS_ODATA,
            "best_for": "Authenticated product metadata lookup and product download.",
        },
        {
            "name": "Copernicus Data Space Download OData",
            "kind": "official Copernicus product download API",
            "endpoint": COPERNICUS_DOWNLOAD,
            "best_for": "Authenticated full product downloads by product UUID.",
        },
    ]
