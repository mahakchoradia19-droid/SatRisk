from __future__ import annotations

"""Optional Celery backend for the job queue.

When CELERY_BROKER_URL is set and `celery` is installed, the API dispatches
registered job types to external workers instead of running them in-process.
This keeps heavy raster scans off the API server's memory entirely.

Start a worker with:

    celery -A app.jobs.celery_worker worker --loglevel=info --concurrency=2

The worker runs jobs through the same registry as the in-process executor, so
behavior is identical — only the process boundary changes. Keep worker
concurrency low (1-2): each deep scan streams satellite scenes and the point of
the external worker is memory isolation, not parallel raster crunching.
"""

from typing import Any

from app.config.settings import get_settings
from app.jobs.registry import run_registered_job

TASK_NAME = "georisk.run_job"


def create_celery_app():
    """Build the Celery app, or return None when Celery is not configured."""
    settings = get_settings()
    if not settings.celery_broker_url:
        return None
    try:
        from celery import Celery
    except ModuleNotFoundError:
        return None

    app = Celery(
        "georisk",
        broker=settings.celery_broker_url,
        backend=settings.celery_result_backend or "rpc://",
    )
    app.conf.update(
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        # One heavy scan per worker slot; prefetching more just queues memory.
        worker_prefetch_multiplier=1,
        task_acks_late=True,
    )

    @app.task(name=TASK_NAME)
    def run_job(job_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        return run_registered_job(job_type, payload)

    return app


# `celery -A app.jobs.celery_worker worker` looks for this attribute.
celery = create_celery_app()
