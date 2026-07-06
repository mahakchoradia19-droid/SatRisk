from __future__ import annotations

import threading
import time
import unittest

from app.jobs.manager import JobManager, JobQueueFullError
from app.jobs.registry import resolve_job, run_registered_job
from app.pipeline.scan_gate import ScanCapacityError, ScanGate


def _wait_for(predicate, timeout: float = 5.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


class JobRetentionTests(unittest.TestCase):
    def test_old_results_are_evicted_but_recent_kept(self) -> None:
        manager = JobManager(max_workers=2)
        manager._max_retained_results = 3
        for index in range(8):
            manager.submit(
                job_type="test",
                payload={"asset_id": f"a{index}"},
                func=lambda payload: {"big": "x" * 1000, "asset": payload["asset_id"]},
            )
        self.assertTrue(
            _wait_for(lambda: all(job.status == "succeeded" for job in manager.list()))
        )
        jobs = manager.list()  # newest first
        with_results = [job for job in jobs if job.result is not None]
        evicted = [job for job in jobs if job.metadata.get("result_evicted")]
        self.assertLessEqual(len(with_results), 3)
        self.assertGreaterEqual(len(evicted), 5)
        # Evicted jobs keep their status and metadata; only the payload is dropped.
        self.assertTrue(all(job.status == "succeeded" for job in evicted))

    def test_queue_backpressure_rejects_when_full(self) -> None:
        manager = JobManager(max_workers=1)
        manager._max_queued = 2
        release = threading.Event()

        def blocker(_payload):
            release.wait(5)
            return {}

        # One running + two queued fills the budget; the next submit must fail fast.
        manager.submit("test", {}, blocker)
        _wait_for(lambda: any(job.status == "running" for job in manager.list()))
        manager.submit("test", {}, blocker)
        manager.submit("test", {}, blocker)
        with self.assertRaises(JobQueueFullError):
            manager.submit("test", {}, blocker)
        release.set()

    def test_stats_reports_backend_and_counts(self) -> None:
        manager = JobManager(max_workers=1)
        stats = manager.stats()
        self.assertEqual(stats["backend"], "threads")  # no broker configured in tests
        self.assertIn("by_status", stats)


class ScanGateTests(unittest.TestCase):
    def test_gate_limits_concurrency(self) -> None:
        gate = ScanGate(max_concurrent=2)
        peak = 0
        active = 0
        lock = threading.Lock()

        def work() -> None:
            nonlocal peak, active
            with gate.slot():
                with lock:
                    active += 1
                    peak = max(peak, active)
                time.sleep(0.05)
                with lock:
                    active -= 1

        threads = [threading.Thread(target=work) for _ in range(6)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(peak, 2)

    def test_bounded_wait_raises_when_saturated(self) -> None:
        gate = ScanGate(max_concurrent=1)
        holding = threading.Event()
        release = threading.Event()

        def holder() -> None:
            with gate.slot():
                holding.set()
                release.wait(5)

        thread = threading.Thread(target=holder)
        thread.start()
        holding.wait(2)
        with self.assertRaises(ScanCapacityError):
            with gate.slot(wait_seconds=0.05):
                pass
        release.set()
        thread.join()
        # Slot is reusable after release.
        with gate.slot(wait_seconds=1):
            pass

    def test_status_reports_active_scans(self) -> None:
        gate = ScanGate(max_concurrent=3)
        self.assertEqual(gate.status()["active_scans"], 0)
        with gate.slot():
            self.assertEqual(gate.status()["active_scans"], 1)
        self.assertEqual(gate.status()["active_scans"], 0)


class JobRegistryTests(unittest.TestCase):
    def test_builtin_jobs_are_registered(self) -> None:
        self.assertIsNotNone(resolve_job("analysis:deep"))
        self.assertIsNotNone(resolve_job("portfolio:analyze"))
        self.assertIsNone(resolve_job("nope:never"))

    def test_unknown_job_type_raises(self) -> None:
        with self.assertRaises(ValueError):
            run_registered_job("nope:never", {})

    def test_celery_disabled_without_broker(self) -> None:
        from app.jobs.celery_worker import create_celery_app

        self.assertIsNone(create_celery_app())  # no CELERY_BROKER_URL in tests


if __name__ == "__main__":
    unittest.main()
