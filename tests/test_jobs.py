from __future__ import annotations

import time
import unittest

from app.jobs.manager import JobManager, job_to_dict


class JobManagerTests(unittest.TestCase):
    def test_job_manager_runs_successful_job(self) -> None:
        manager = JobManager(max_workers=1)

        job = manager.submit("test", {"value": 2}, lambda payload: {"value": payload["value"] + 1})

        for _ in range(30):
            current = manager.get(job.job_id)
            if current and current.status == "succeeded":
                break
            time.sleep(0.01)

        current = manager.get(job.job_id)
        self.assertIsNotNone(current)
        self.assertEqual(current.status, "succeeded")
        self.assertEqual(current.result["value"], 3)
        self.assertEqual(job_to_dict(current)["job_id"], job.job_id)

    def test_job_manager_captures_failure(self) -> None:
        manager = JobManager(max_workers=1)

        def fail(_: dict) -> dict:
            raise ValueError("bad job")

        job = manager.submit("test", {}, fail)

        for _ in range(30):
            current = manager.get(job.job_id)
            if current and current.status == "failed":
                break
            time.sleep(0.01)

        current = manager.get(job.job_id)
        self.assertIsNotNone(current)
        self.assertEqual(current.status, "failed")
        self.assertIn("bad job", current.error)


if __name__ == "__main__":
    unittest.main()

