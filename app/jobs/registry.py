from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

JobFunction = Callable[[dict[str, Any]], dict[str, Any]]


@dataclass(frozen=True)
class JobSpec:
    """A named, serializable job: everything an external worker needs to run it.

    Registered jobs take a plain-JSON payload and return a plain-JSON result, so
    they can cross a message broker to a Celery worker unchanged. Jobs built from
    closures (non-serializable) stay on the in-process executor.
    """

    job_type: str
    func: JobFunction
    on_success: Callable[[dict[str, Any]], dict[str, Any]] | None = None


_REGISTRY: dict[str, JobSpec] = {}


def register_job(
    job_type: str,
    func: JobFunction,
    on_success: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
) -> None:
    _REGISTRY[job_type] = JobSpec(job_type=job_type, func=func, on_success=on_success)


def resolve_job(job_type: str) -> JobSpec | None:
    _ensure_builtin_jobs()
    return _REGISTRY.get(job_type)


def run_registered_job(job_type: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Entry point for external workers (Celery): run a job by name."""
    spec = resolve_job(job_type)
    if spec is None:
        raise ValueError(f"Unknown job type: {job_type}")
    result = spec.func(payload)
    if spec.on_success:
        result = spec.on_success(result)
    return result


_builtin_registered = False


def _ensure_builtin_jobs() -> None:
    """Register the built-in job types.

    Imports happen here, not at module import, so the registry can be imported by
    both the API process and a Celery worker without circular imports.
    """
    global _builtin_registered
    if _builtin_registered:
        return
    _builtin_registered = True

    from app.pipeline.deep_analysis import run_deep_live_analysis
    from app.storage.service import storage_service

    register_job("analysis:deep", run_deep_live_analysis, on_success=storage_service.save_analysis)

    def _run_portfolio_by_id(payload: dict[str, Any]) -> dict[str, Any]:
        from app.portfolio.service import run_portfolio_analysis
        from app.portfolio.store import portfolio_store

        portfolio = portfolio_store.get(payload["portfolio_id"])
        if portfolio is None:
            raise ValueError(f"Portfolio not found: {payload['portfolio_id']}")
        return run_portfolio_analysis(portfolio)

    register_job("portfolio:analyze", _run_portfolio_by_id)
