from __future__ import annotations

import unittest

from app.config.settings import AppSettings
from app.models.analysis_models import demo_request_payload
from app.pipeline.analysis import run_asset_risk_analysis
from app.storage.service import StorageService


def _settings() -> AppSettings:
    return AppSettings(
        app_name="test",
        app_env="test",
        api_key=None,
        enable_postgis=False,
        enable_qdrant=False,
        strict_external_services=False,
        postgis_dsn="postgresql://example",
        qdrant_url="http://example",
        qdrant_collection="test",
        export_dir="exports",
        download_dir="downloads",
        data_dir="data",
        max_background_jobs=2,
        max_queued_jobs=8,
        max_retained_job_results=10,
        max_concurrent_heavy_scans=2,
        inline_scan_wait_seconds=1.0,
        raster_window_max_size=512,
        gdal_cache_max_mb=128,
        celery_broker_url=None,
        celery_result_backend=None,
        gemini_api_key=None,
        gemini_model="gemini-2.0-flash",
        anthropic_api_key=None,
        anthropic_model="claude-sonnet-5",
        openai_api_key=None,
        openai_model="gpt-4o",
        perplexity_api_key=None,
        perplexity_model="sonar-pro",
        narrative_provider=None,
        monitor_interval_seconds=3600,
        monitor_score_delta=10,
        alert_webhook_url=None,
    )


class StorageServiceTests(unittest.TestCase):
    def test_storage_service_saves_to_memory_without_external_services(self) -> None:
        service = StorageService(_settings())
        analysis = service.save_analysis(run_asset_risk_analysis(demo_request_payload()))

        self.assertIn("analysis_id", analysis["run"])
        self.assertIsNotNone(service.get_by_asset_id("warehouse-mumbai-demo"))
        self.assertEqual(len(service.list_runs()), 1)

    def test_status_reports_local_mode(self) -> None:
        service = StorageService(_settings())
        status = service.status()

        self.assertEqual(status["mode"], "local")
        self.assertTrue(status["memory"]["available"])


if __name__ == "__main__":
    unittest.main()

