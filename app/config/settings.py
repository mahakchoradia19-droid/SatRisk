from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class AppSettings:
    app_name: str
    app_env: str
    api_key: str | None
    enable_postgis: bool
    enable_qdrant: bool
    strict_external_services: bool
    postgis_dsn: str
    qdrant_url: str
    qdrant_collection: str
    export_dir: str
    download_dir: str
    data_dir: str
    max_background_jobs: int
    max_queued_jobs: int
    max_retained_job_results: int
    max_concurrent_heavy_scans: int
    inline_scan_wait_seconds: float
    raster_window_max_size: int
    gdal_cache_max_mb: int
    celery_broker_url: str | None
    celery_result_backend: str | None
    gemini_api_key: str | None
    gemini_model: str
    anthropic_api_key: str | None
    anthropic_model: str
    openai_api_key: str | None
    openai_model: str
    perplexity_api_key: str | None
    perplexity_model: str
    narrative_provider: str | None
    monitor_interval_seconds: int
    monitor_score_delta: int
    alert_webhook_url: str | None


def get_settings() -> AppSettings:
    return AppSettings(
        app_name=os.getenv("APP_NAME", "GeoRisk Copilot"),
        app_env=os.getenv("APP_ENV", "local"),
        api_key=_none_if_blank(os.getenv("API_KEY")),
        enable_postgis=_bool_env("ENABLE_POSTGIS", default=False),
        enable_qdrant=_bool_env("ENABLE_QDRANT", default=False),
        strict_external_services=_bool_env("STRICT_EXTERNAL_SERVICES", default=False),
        postgis_dsn=os.getenv("POSTGIS_DSN", "postgresql://flood:flood@localhost:55432/flood_risk"),
        qdrant_url=os.getenv("QDRANT_URL", "http://localhost:6333"),
        qdrant_collection=os.getenv("QDRANT_COLLECTION", "flood_risk_evidence"),
        export_dir=os.getenv("EXPORT_DIR", "exports"),
        download_dir=os.getenv("DOWNLOAD_DIR", "downloads"),
        data_dir=os.getenv("DATA_DIR", "data"),
        max_background_jobs=int(os.getenv("MAX_BACKGROUND_JOBS", "4")),
        max_queued_jobs=int(os.getenv("MAX_QUEUED_JOBS", "32")),
        max_retained_job_results=int(os.getenv("MAX_RETAINED_JOB_RESULTS", "40")),
        max_concurrent_heavy_scans=int(os.getenv("MAX_CONCURRENT_HEAVY_SCANS", "2")),
        inline_scan_wait_seconds=float(os.getenv("INLINE_SCAN_WAIT_SECONDS", "10")),
        raster_window_max_size=int(os.getenv("RASTER_WINDOW_MAX_SIZE", "512")),
        gdal_cache_max_mb=int(os.getenv("GDAL_CACHE_MAX_MB", "128")),
        celery_broker_url=_none_if_blank(os.getenv("CELERY_BROKER_URL")),
        celery_result_backend=_none_if_blank(os.getenv("CELERY_RESULT_BACKEND")),
        gemini_api_key=_none_if_blank(os.getenv("GEMINI_API_KEY")),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.0-flash"),
        anthropic_api_key=_none_if_blank(os.getenv("ANTHROPIC_API_KEY")),
        anthropic_model=os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5"),
        openai_api_key=_none_if_blank(os.getenv("OPENAI_API_KEY")),
        openai_model=os.getenv("OPENAI_MODEL", "gpt-4o"),
        perplexity_api_key=_none_if_blank(os.getenv("PERPLEXITY_API_KEY")),
        perplexity_model=os.getenv("PERPLEXITY_MODEL", "sonar-pro"),
        narrative_provider=_none_if_blank(os.getenv("NARRATIVE_PROVIDER")),
        monitor_interval_seconds=int(os.getenv("MONITOR_INTERVAL_SECONDS", "21600")),
        monitor_score_delta=int(os.getenv("MONITOR_SCORE_DELTA", "10")),
        alert_webhook_url=_none_if_blank(os.getenv("ALERT_WEBHOOK_URL")),
    )


def _bool_env(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _none_if_blank(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None
