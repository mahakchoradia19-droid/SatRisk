from __future__ import annotations

import threading
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Callable

from app.config.settings import get_settings
from app.jobs.registry import resolve_job

JobFunction = Callable[[dict[str, Any]], dict[str, Any]]

TERMINAL_STATUSES = {"succeeded", "failed"}


class JobQueueFullError(RuntimeError):
    """Raised when the background queue is saturated; callers should retry later."""


@dataclass
class JobRecord:
    job_id: str
    job_type: str
    status: str
    created_at: str
    updated_at: str
    result: dict[str, Any] | None = None
    error: str | None = None
    traceback: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


class JobManager:
    """Background job runner with bounded memory.

    Three protections keep a long-running server from OOM-crashing:
    - a bounded queue: submits beyond `max_queued_jobs` are rejected (backpressure)
      instead of piling futures into the executor,
    - result retention: only the most recent `max_retained_job_results` terminal
      results are kept in memory — deep-analysis results embed base64 satellite
      images, so an unbounded job dict grows without limit,
    - optional Celery dispatch: when CELERY_BROKER_URL is configured, registered
      job types run in external workers and never touch this process's memory.
    """

    def __init__(self, max_workers: int | None = None):
        settings = get_settings()
        self._executor = ThreadPoolExecutor(max_workers=max_workers or settings.max_background_jobs)
        self._max_queued = settings.max_queued_jobs
        self._max_retained_results = settings.max_retained_job_results
        self._jobs: dict[str, JobRecord] = {}
        self._lock = threading.Lock()
        self._celery_app = None
        self._celery_checked = False

    def submit(
        self,
        job_type: str,
        payload: dict[str, Any],
        func: JobFunction,
        on_success: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    ) -> JobRecord:
        now = _now()
        job = JobRecord(
            job_id=uuid.uuid4().hex,
            job_type=job_type,
            status="queued",
            created_at=now,
            updated_at=now,
            metadata={"asset_id": payload.get("asset_id"), "asset_name": payload.get("asset_name")},
        )

        celery_app = self._celery() if resolve_job(job_type) else None
        with self._lock:
            queued = sum(1 for item in self._jobs.values() if item.status == "queued")
            if queued >= self._max_queued:
                raise JobQueueFullError(
                    f"Job queue is full ({queued} queued). Retry shortly or raise MAX_QUEUED_JOBS."
                )
            self._jobs[job.job_id] = job
            self._prune_locked()

        if celery_app is not None:
            async_result = celery_app.send_task(
                "georisk.run_job", args=[job_type, payload], task_id=job.job_id
            )
            job.metadata["backend"] = "celery"
            job.metadata["celery_task_id"] = async_result.id
        else:
            self._executor.submit(self._run, job.job_id, payload, func, on_success)
        return job

    def get(self, job_id: str) -> JobRecord | None:
        job = self._jobs.get(job_id)
        if job is not None and job.metadata.get("backend") == "celery":
            self._refresh_from_celery(job)
        return job

    def list(self) -> list[JobRecord]:
        for job in list(self._jobs.values()):
            if job.metadata.get("backend") == "celery" and job.status not in TERMINAL_STATUSES:
                self._refresh_from_celery(job)
        return sorted(self._jobs.values(), key=lambda item: item.created_at, reverse=True)

    def stats(self) -> dict[str, Any]:
        with self._lock:
            by_status: dict[str, int] = {}
            for job in self._jobs.values():
                by_status[job.status] = by_status.get(job.status, 0) + 1
        return {
            "jobs_tracked": sum(by_status.values()),
            "by_status": by_status,
            "max_queued_jobs": self._max_queued,
            "max_retained_job_results": self._max_retained_results,
            "backend": "celery" if self._celery() else "threads",
        }

    def _run(
        self,
        job_id: str,
        payload: dict[str, Any],
        func: JobFunction,
        on_success: Callable[[dict[str, Any]], dict[str, Any]] | None,
    ) -> None:
        job = self._jobs[job_id]
        job.status = "running"
        job.updated_at = _now()
        try:
            result = func(payload)
            if on_success:
                result = on_success(result)
            job.result = result
            job.status = "succeeded"
        except Exception as exc:  # noqa: BLE001 - job runner must capture failures for the API.
            job.error = str(exc)
            job.traceback = traceback.format_exc()
            job.status = "failed"
        finally:
            job.updated_at = _now()
            with self._lock:
                self._prune_locked()

    def _prune_locked(self) -> None:
        """Evict old terminal results so job history cannot grow without bound."""
        terminal = sorted(
            (job for job in self._jobs.values() if job.status in TERMINAL_STATUSES),
            key=lambda item: item.updated_at,
            reverse=True,
        )
        for job in terminal[self._max_retained_results :]:
            if job.result is not None or job.traceback is not None:
                job.result = None
                job.traceback = None
                job.metadata["result_evicted"] = True
        # Drop the oldest records entirely once the dict itself gets large.
        for job in terminal[self._max_retained_results * 5 :]:
            self._jobs.pop(job.job_id, None)

    def _celery(self):
        if not self._celery_checked:
            self._celery_checked = True
            from app.jobs.celery_worker import create_celery_app

            self._celery_app = create_celery_app()
        return self._celery_app

    def _refresh_from_celery(self, job: JobRecord) -> None:
        app = self._celery()
        if app is None or job.status in TERMINAL_STATUSES:
            return
        async_result = app.AsyncResult(job.metadata.get("celery_task_id", job.job_id))
        state = async_result.state
        if state == "SUCCESS":
            job.result = async_result.result
            job.status = "succeeded"
        elif state == "FAILURE":
            job.error = str(async_result.result)
            job.status = "failed"
        elif state in {"STARTED", "RETRY"}:
            job.status = "running"
        job.updated_at = _now()
        if job.status in TERMINAL_STATUSES:
            with self._lock:
                self._prune_locked()


def job_to_dict(job: JobRecord, include_result: bool = True) -> dict[str, Any]:
    payload = {
        "job_id": job.job_id,
        "job_type": job.job_type,
        "status": job.status,
        "created_at": job.created_at,
        "updated_at": job.updated_at,
        "error": job.error,
        "metadata": job.metadata,
    }
    if include_result:
        payload["result"] = job.result
    return payload


def _now() -> str:
    return datetime.now(UTC).isoformat()


job_manager = JobManager()
