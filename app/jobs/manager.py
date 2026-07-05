from __future__ import annotations

import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Callable

from app.config.settings import get_settings

JobFunction = Callable[[dict[str, Any]], dict[str, Any]]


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
    def __init__(self, max_workers: int | None = None):
        self._executor = ThreadPoolExecutor(max_workers=max_workers or get_settings().max_background_jobs)
        self._jobs: dict[str, JobRecord] = {}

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
        self._jobs[job.job_id] = job
        self._executor.submit(self._run, job.job_id, payload, func, on_success)
        return job

    def get(self, job_id: str) -> JobRecord | None:
        return self._jobs.get(job_id)

    def list(self) -> list[JobRecord]:
        return sorted(self._jobs.values(), key=lambda item: item.created_at, reverse=True)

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

