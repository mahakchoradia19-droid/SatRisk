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

# Platform tier: the dashboard's whole workflow (portfolios, scans, monitoring,
# alerts, jobs, reports) is pure Python — the same services the FastAPI app
# uses, imported directly so the no-install server supports the full UI.
from app.jobs.manager import JobQueueFullError, job_manager, job_to_dict
from app.monitoring.alerts import alert_store
from app.monitoring.scheduler import monitoring_scheduler
from app.portfolio.models import (
    PortfolioValidationError,
    new_portfolio,
    parse_portfolio_csv,
    parse_portfolio_geojson,
)
from app.portfolio.service import run_portfolio_analysis
from app.portfolio.store import portfolio_store
from app.reports.html_report import (
    build_asset_report_html,
    build_portfolio_report_html,
    save_report_html,
    save_report_text,
)
from app.reports.narrative import build_narrative_report
from app.storage.service import storage_service

STATIC_DIR = ROOT / "app" / "static"


class DemoApiError(Exception):
    def __init__(self, detail: str, status: int = 400):
        super().__init__(detail)
        self.detail = detail
        self.status = status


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
        parsed = urlparse(self.path)
        path = parsed.path
        query = dict(
            part.split("=", 1) if "=" in part else (part, "")
            for part in parsed.query.split("&")
            if part
        )
        if path == "/health":
            self._send_json(
                {"status": "ok", "server": "no-install demo server", "auth": {"api_key_required": False}}
            )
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
        try:
            handled = self._platform_get(path, query)
        except DemoApiError as exc:
            self._send_json({"detail": exc.detail}, status=exc.status)
            return
        except Exception as exc:  # noqa: BLE001 - demo server returns readable errors.
            self._send_json({"detail": str(exc)}, status=400)
            return
        if handled is not None:
            self._send_json(handled)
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

    # ---------------------------------------------------------- platform tier

    def _platform_get(self, path: str, query: dict[str, str]):
        """Dashboard read endpoints. Returns None when the path is not ours."""
        if path == "/api/portfolios":
            return [p.to_dict(include_assets=False) for p in portfolio_store.list()]
        if path == "/api/monitoring/status":
            status = monitoring_scheduler.status()
            status["capacity"] = job_manager.stats()
            return status
        if path == "/api/alerts":
            unack = query.get("unacknowledged_only", "false").lower() == "true"
            return alert_store.list(
                include_acknowledged=not unack, limit=int(query.get("limit", "100"))
            )
        if path == "/api/jobs":
            return [job_to_dict(job, include_result=False) for job in job_manager.list()]
        if path.startswith("/api/jobs/"):
            job = job_manager.get(path.rsplit("/", 1)[1])
            if job is None:
                raise DemoApiError("Job not found.", 404)
            return job_to_dict(job)
        if path.startswith("/api/portfolios/") and path.endswith("/snapshot"):
            portfolio_id = path.split("/")[3]
            snapshot = portfolio_store.latest_snapshot(portfolio_id)
            if not snapshot:
                raise DemoApiError("No analysis snapshot yet. Run a scan first.", 404)
            return snapshot
        if path.startswith("/api/portfolios/") and path.count("/") == 3:
            portfolio = portfolio_store.get(path.rsplit("/", 1)[1])
            if portfolio is None:
                raise DemoApiError("Portfolio not found.", 404)
            return portfolio.to_dict(include_assets=True)
        return None

    def _platform_post(self, path: str, payload: dict):
        """Dashboard write endpoints. Returns None when the path is not ours."""
        if path == "/api/portfolios":
            name = str(payload.get("name") or "").strip()
            if not name:
                raise DemoApiError("Send a portfolio name.")
            try:
                if payload.get("csv"):
                    assets = parse_portfolio_csv(str(payload["csv"]))
                elif payload.get("geojson"):
                    assets = parse_portfolio_geojson(payload["geojson"])
                else:
                    raise PortfolioValidationError("Send assets as 'csv' or 'geojson'.")
            except PortfolioValidationError as exc:
                raise DemoApiError(str(exc)) from exc
            portfolio = new_portfolio(
                name=name,
                org_id="default",
                assets=assets,
                analysis_mode=str(payload.get("analysis_mode", "demo")),
            )
            portfolio_store.save(portfolio)
            return portfolio.to_dict(include_assets=False)
        if path.startswith("/api/portfolios/") and path.endswith("/scan"):
            portfolio = self._require_portfolio(path.split("/")[3])
            return monitoring_scheduler.scan_portfolio(portfolio)
        if path.startswith("/api/portfolios/") and path.endswith("/analyze"):
            portfolio = self._require_portfolio(path.split("/")[3])
            return run_portfolio_analysis(portfolio)
        if path.startswith("/api/portfolios/") and path.endswith("/monitoring"):
            portfolio = self._require_portfolio(path.split("/")[3])
            portfolio.monitoring_enabled = bool(payload.get("enabled", True))
            portfolio_store.save(portfolio)
            if portfolio.monitoring_enabled:
                monitoring_scheduler.start()
            return portfolio.to_dict(include_assets=False)
        if path.startswith("/api/alerts/") and path.endswith("/ack"):
            alert = alert_store.acknowledge(path.split("/")[3])
            if alert is None:
                raise DemoApiError("Alert not found.", 404)
            return alert
        if path == "/api/analyze/deep":
            from app.pipeline.deep_analysis import run_deep_live_analysis

            if "aoi" not in payload:
                raise DemoApiError("Send an AOI polygon.")
            if payload.get("background"):
                try:
                    job = job_manager.submit(
                        job_type="analysis:deep",
                        payload=payload,
                        func=run_deep_live_analysis,
                        on_success=storage_service.save_analysis,
                    )
                except JobQueueFullError as exc:
                    raise DemoApiError(str(exc), 429) from exc
                return job_to_dict(job, include_result=False)
            return storage_service.save_analysis(run_deep_live_analysis(payload))
        if path == "/api/reports/asset":
            asset_id = payload.get("asset_id")
            analysis = storage_service.get_by_asset_id(str(asset_id)) if asset_id else None
            if not analysis:
                raise DemoApiError("No stored analysis for this asset_id. Run an analysis first.", 404)
            html_text = build_asset_report_html(analysis)
            report_path = save_report_html(html_text, f"{asset_id}_risk_report")
            return {"message": "Asset HTML report created.", "file_path": str(report_path), "html": html_text}
        if path == "/api/reports/narrative":
            asset_id = payload.get("asset_id")
            analysis = storage_service.get_by_asset_id(str(asset_id)) if asset_id else None
            if not analysis:
                raise DemoApiError("No stored analysis for this asset_id. Run an analysis first.", 404)
            report = build_narrative_report(analysis)
            report_path = save_report_text(report["report_markdown"], f"{asset_id}_narrative_report")
            return {"message": "Narrative report created.", "file_path": str(report_path), **report}
        if path.startswith("/api/reports/portfolio/"):
            portfolio_id = path.rsplit("/", 1)[1]
            portfolio = self._require_portfolio(portfolio_id)
            snapshot = portfolio_store.latest_snapshot(portfolio_id)
            if not snapshot:
                snapshot = run_portfolio_analysis(portfolio)
            html_text = build_portfolio_report_html(portfolio.to_dict(include_assets=False), snapshot)
            report_path = save_report_html(html_text, f"{portfolio_id}_portfolio_report")
            return {"message": "Portfolio HTML report created.", "file_path": str(report_path), "html": html_text}
        return None

    @staticmethod
    def _require_portfolio(portfolio_id: str):
        portfolio = portfolio_store.get(portfolio_id)
        if portfolio is None:
            raise DemoApiError("Portfolio not found.", 404)
        return portfolio

    def do_DELETE(self) -> None:
        path = urlparse(self.path).path
        if path.startswith("/api/portfolios/") and path.count("/") == 3:
            if portfolio_store.delete(path.rsplit("/", 1)[1]):
                self._send_json({"message": "Portfolio deleted."})
            else:
                self._send_json({"detail": "Portfolio not found."}, status=404)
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
        content_length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(content_length)
        try:
            payload = json.loads(body.decode("utf-8")) if body else demo_request_payload()
            if path not in allowed_paths:
                handled = self._platform_post(path, payload if isinstance(payload, dict) else {})
                if handled is not None:
                    self._send_json(handled)
                    return
                self._send_json({"detail": "Not found"}, status=404)
                return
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
        except DemoApiError as exc:
            self._send_json({"detail": exc.detail}, status=exc.status)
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
