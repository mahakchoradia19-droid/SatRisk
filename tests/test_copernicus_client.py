from __future__ import annotations

import json
import os
import unittest
from unittest.mock import patch

from app.satellite.copernicus_client import (
    CopernicusSettings,
    _normalize_stac_datetime,
    copernicus_status,
    get_copernicus_access_token,
    search_copernicus_products,
    summarize_copernicus_products,
)


class _FakeResponse:
    def __init__(self, payload: dict):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        return None

    def read(self) -> bytes:
        return json.dumps(self.payload).encode("utf-8")


class CopernicusClientTests(unittest.TestCase):
    def tearDown(self) -> None:
        os.environ.pop("COPERNICUS_USERNAME", None)
        os.environ.pop("COPERNICUS_PASSWORD", None)

    def test_copernicus_status_reports_missing_credentials(self) -> None:
        status = copernicus_status()

        self.assertFalse(status["configured"])
        self.assertIn("OData product downloads need credentials", status["message"])

    def test_token_request_uses_configured_credentials(self) -> None:
        settings = CopernicusSettings(
            username="user@example.com",
            password="secret",
            client_id="cdse-public",
            token_url="https://identity.example/token",
            odata_endpoint="https://catalogue.example/odata/v1",
            download_endpoint="https://download.example/odata/v1",
            stac_endpoint="https://stac.example/v1",
        )

        with patch(
            "urllib.request.urlopen",
            return_value=_FakeResponse({"access_token": "abc123token"}),
        ) as urlopen:
            token = get_copernicus_access_token(settings)

        self.assertEqual(token, "abc123token")
        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, "https://identity.example/token")

    def test_product_search_builds_odata_query(self) -> None:
        settings = CopernicusSettings(
            username=None,
            password=None,
            client_id="cdse-public",
            token_url="https://identity.example/token",
            odata_endpoint="https://catalogue.example/odata/v1",
            download_endpoint="https://download.example/odata/v1",
            stac_endpoint="https://stac.example/v1",
        )
        payload = {
            "value": [
                {
                    "Id": "product-id",
                    "Name": "S2_PRODUCT",
                    "Collection": {"Name": "SENTINEL-2"},
                    "ContentDate": {"Start": "2024-07-10T00:00:00Z", "End": "2024-07-10T00:10:00Z"},
                    "Online": True,
                    "ContentLength": 123,
                }
            ]
        }

        with patch("urllib.request.urlopen", return_value=_FakeResponse(payload)) as urlopen:
            result = search_copernicus_products(
                bbox=[72.7, 18.8, 73.1, 19.3],
                settings=settings,
            )

        request = urlopen.call_args.args[0]
        self.assertIn("Products?", request.full_url)
        self.assertIn("OData.CSC.Intersects", request.full_url)
        self.assertEqual(len(result["value"]), 1)

    def test_summarize_products_is_small_and_readable(self) -> None:
        products = summarize_copernicus_products(
            {
                "value": [
                    {
                        "Id": "product-id",
                        "Name": "S2_PRODUCT",
                        "Collection": {"Name": "SENTINEL-2"},
                        "ContentDate": {"Start": "start", "End": "end"},
                        "Online": True,
                        "ContentLength": 123,
                    }
                ]
            }
        )

        self.assertEqual(products[0]["id"], "product-id")
        self.assertEqual(products[0]["collection"], "SENTINEL-2")

    def test_copernicus_stac_datetime_normalizes_plain_dates(self) -> None:
        self.assertEqual(
            _normalize_stac_datetime("2024-07-01/2024-07-31"),
            "2024-07-01T00:00:00Z/2024-07-31T23:59:59Z",
        )


if __name__ == "__main__":
    unittest.main()
