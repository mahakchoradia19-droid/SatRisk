from __future__ import annotations

import json
import sys
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np

from app.export.geojson_export import analysis_to_geojson, save_geojson_export
from app.export.qgis_export import save_qgis_project
from app.models.analysis_models import demo_request_payload
from app.pipeline.analysis import run_asset_risk_analysis
from app.pipeline.live_analysis import run_live_sentinel1_analysis, run_live_sentinel2_analysis
from app.pipeline.live_satellite import describe_live_processing_requirements
from app.pipeline.metrics import compare_binary_masks, metrics_to_dict
from app.qgis.pyqgis_bridge import pyqgis_status_dict
from app.satellite.copernicus_client import (
    CopernicusError,
    copernicus_stac_response,
    copernicus_status,
    download_copernicus_product,
    get_copernicus_access_token,
    search_copernicus_products,
    summarize_copernicus_products,
)
from app.satellite.planetary_computer import planetary_computer_status
from app.satellite.scene_planner import make_scene_search_plan, scene_plan_to_dict
from app.satellite.stac_client import search_stac_items, summarize_stac_items
from app.utils.geo import bbox_from_polygon

STATIC_DIR = ROOT / "app" / "static"


class DemoHandler(BaseHTTPRequestHandler):
    def _send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: Path, content_type: str) -> None:
        body = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/health":
            self._send_json({"status": "ok", "server": "no-install demo server"})
            return
        if path == "/api/demo-request":
            self._send_json(demo_request_payload())
            return
        if path == "/api/live/requirements":
            self._send_json(describe_live_processing_requirements())
            return
        if path == "/api/integrations/status":
            self._send_json(
                {
                    "pyqgis": pyqgis_status_dict(),
                    "planetary_computer": planetary_computer_status(),
                    "copernicus": copernicus_status(),
                }
            )
            return
        if path == "/api/copernicus/status":
            self._send_json(copernicus_status())
            return
        if path in {"/", "/index.html"}:
            self._send_file(STATIC_DIR / "index.html", "text/html")
            return
        if path == "/static/styles.css":
            self._send_file(STATIC_DIR / "styles.css", "text/css")
            return
        if path == "/static/app.js":
            self._send_file(STATIC_DIR / "app.js", "application/javascript")
            return
        self._send_json({"detail": "Not found"}, status=404)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        allowed_paths = {
            "/api/analyze",
            "/api/analyze/live",
            "/api/analyze/live-sar",
            "/api/export/geojson",
            "/api/export/qgis",
            "/api/evaluate",
            "/api/satellite/plan",
            "/api/satellite/search",
            "/api/copernicus/token-check",
            "/api/copernicus/stac/search",
            "/api/copernicus/products/search",
            "/api/copernicus/products/download",
        }
        if path not in allowed_paths:
            self._send_json({"detail": "Not found"}, status=404)
            return

        content_length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(content_length)
        try:
            payload = json.loads(body.decode("utf-8")) if body else demo_request_payload()
            if path == "/api/analyze":
                self._send_json(run_asset_risk_analysis(payload))
                return
            if path == "/api/analyze/live":
                self._send_json(run_live_sentinel2_analysis(payload))
                return
            if path == "/api/analyze/live-sar":
                self._send_json(run_live_sentinel1_analysis(payload))
                return
            if path == "/api/export/geojson":
                analysis = run_asset_risk_analysis(payload)
                file_path = save_geojson_export(analysis, ROOT / "exports")
                self._send_json(
                    {
                        "message": "GeoJSON export created.",
                        "file_path": str(file_path),
                        "geojson": analysis_to_geojson(analysis),
                    }
                )
                return
            if path == "/api/export/qgis":
                analysis = run_asset_risk_analysis(payload)
                paths = save_qgis_project(analysis, ROOT / "exports")
                self._send_json(
                    {
                        "message": "QGIS project export created.",
                        "geojson_path": str(paths["geojson_path"]),
                        "qgis_project_path": str(paths["qgis_project_path"]),
                    }
                )
                return
            if path == "/api/evaluate":
                metrics = compare_binary_masks(
                    np.array(payload["predicted_mask"], dtype=bool),
                    np.array(payload["reference_mask"], dtype=bool),
                )
                self._send_json({"message": "Evaluation complete.", "metrics": metrics_to_dict(metrics)})
                return
            if path == "/api/satellite/plan":
                plans = make_scene_search_plan(
                    aoi=payload["aoi"],
                    event_date=date.fromisoformat(payload.get("event_date", "2024-07-15")),
                    days_before=int(payload.get("days_before", 30)),
                    days_after=int(payload.get("days_after", 10)),
                    limit=int(payload.get("limit", 8)),
                    sentinel2_cloud_cover_lte=float(payload.get("cloud_cover_lte", 80)),
                )
                self._send_json(
                    {
                        "message": "Satellite scene plan created.",
                        "plans": [scene_plan_to_dict(plan) for plan in plans],
                    }
                )
                return
            if path == "/api/satellite/search":
                bbox = payload["bbox"] if "bbox" in payload else bbox_from_polygon(payload["aoi"])
                result = search_stac_items(
                    bbox=bbox,
                    date_range=payload.get("date_range", "2024-01-01/2024-12-31"),
                    collections=payload.get("collections"),
                    limit=int(payload.get("limit", 5)),
                    cloud_cover_lte=payload.get("cloud_cover_lte"),
                    endpoint=payload.get("endpoint"),
                    bearer_token=payload.get("bearer_token"),
                )
                self._send_json(
                    {
                        "items": summarize_stac_items(result),
                        "raw_count": len(result.get("features", [])),
                        "error": result.get("error"),
                        "request_body": result.get("request_body"),
                        "endpoint": result.get("endpoint", payload.get("endpoint")),
                    }
                )
                return
            if path == "/api/copernicus/token-check":
                token = get_copernicus_access_token()
                self._send_json(
                    {"message": "Copernicus token request succeeded.", "token_preview": f"{token[:12]}..."}
                )
                return
            if path == "/api/copernicus/stac/search":
                self._send_json(copernicus_stac_response(payload))
                return
            if path == "/api/copernicus/products/search":
                result = search_copernicus_products(
                    bbox=payload.get("bbox"),
                    aoi=payload.get("aoi"),
                    date_start=payload.get("date_start", "2024-01-01T00:00:00.000Z"),
                    date_end=payload.get("date_end", "2024-12-31T23:59:59.999Z"),
                    collection_name=payload.get("collection_name", "SENTINEL-2"),
                    limit=int(payload.get("limit", 10)),
                )
                self._send_json(
                    {
                        "products": summarize_copernicus_products(result),
                        "raw_count": len(result.get("value", [])),
                        "error": result.get("error"),
                        "url": result.get("url"),
                    }
                )
                return
            if path == "/api/copernicus/products/download":
                product_id = payload.get("product_id")
                if not product_id:
                    self._send_json({"detail": "Send product_id."}, status=400)
                    return
                path = download_copernicus_product(
                    product_id=str(product_id),
                    output_dir=payload.get("output_dir", str(ROOT / "downloads" / "copernicus")),
                )
                self._send_json(
                    {"message": "Copernicus product downloaded.", "file_path": str(path)}
                )
                return
        except CopernicusError as exc:
            self._send_json({"detail": str(exc)}, status=400)
        except Exception as exc:  # noqa: BLE001 - demo server should return readable errors.
            self._send_json({"detail": str(exc)}, status=400)

    def log_message(self, format: str, *args: object) -> None:
        print(f"[demo-server] {self.address_string()} - {format % args}")


def main() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 8000), DemoHandler)
    print("GeoRisk Copilot demo server running at http://127.0.0.1:8000")
    print("Press Ctrl+C to stop.")
    server.serve_forever()


if __name__ == "__main__":
    main()
