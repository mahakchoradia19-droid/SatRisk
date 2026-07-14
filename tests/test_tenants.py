from __future__ import annotations

import tempfile
import unittest

from app.tenants.metering import QuotaExceededError, RateLimitExceededError, UsageMeter
from app.tenants.registry import TenantError, TenantRegistry


class TenantRegistryTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.registry = TenantRegistry(data_dir=self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_create_org_returns_key_once_and_resolves_it(self) -> None:
        created = self.registry.create_org("Acme Insurance", plan="professional")
        self.assertTrue(created["api_key"].startswith("grk_"))
        resolved = self.registry.resolve_key(created["api_key"])
        self.assertEqual(resolved["org_id"], created["org_id"])
        self.assertEqual(resolved["plan"], "professional")
        self.assertNotIn("api_key", resolved)

    def test_unknown_key_and_unknown_plan_are_rejected(self) -> None:
        self.assertIsNone(self.registry.resolve_key("grk_not-a-real-key"))
        with self.assertRaises(TenantError):
            self.registry.create_org("Bad Plan Org", plan="platinum")

    def test_duplicate_org_name_is_rejected(self) -> None:
        self.registry.create_org("Acme")
        with self.assertRaises(TenantError):
            self.registry.create_org("acme")

    def test_rotate_key_invalidates_old_key(self) -> None:
        created = self.registry.create_org("Rotator")
        rotated = self.registry.rotate_key(created["org_id"])
        self.assertIsNone(self.registry.resolve_key(created["api_key"]))
        self.assertIsNotNone(self.registry.resolve_key(rotated["api_key"]))

    def test_deactivated_org_key_stops_resolving(self) -> None:
        created = self.registry.create_org("Gone Corp")
        self.registry.deactivate(created["org_id"])
        self.assertIsNone(self.registry.resolve_key(created["api_key"]))

    def test_registry_persists_hashed_keys_only(self) -> None:
        created = self.registry.create_org("Persist Co")
        raw = ""
        if self._tmp.name:
            with open(f"{self._tmp.name}/tenants.json", encoding="utf-8") as f:
                raw = f.read()
        self.assertNotIn(created["api_key"], raw)
        reloaded = TenantRegistry(data_dir=self._tmp.name)
        self.assertIsNotNone(reloaded.resolve_key(created["api_key"]))


class UsageMeterTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.meter = UsageMeter(data_dir=self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_records_usage_per_endpoint(self) -> None:
        self.meter.record("org-1", "portfolios.analyze", monthly_quota=100, rate_per_minute=60)
        self.meter.record("org-1", "portfolios.analyze", monthly_quota=100, rate_per_minute=60)
        self.meter.record("org-1", "alerts.list", monthly_quota=100, rate_per_minute=60)
        report = self.meter.usage_report("org-1", monthly_quota=100)
        self.assertEqual(report["calls_used"], 3)
        self.assertEqual(report["calls_remaining"], 97)
        self.assertEqual(report["endpoints"]["portfolios.analyze"], 2)

    def test_quota_enforced(self) -> None:
        self.meter.record("org-1", "x", monthly_quota=1, rate_per_minute=60)
        with self.assertRaises(QuotaExceededError):
            self.meter.record("org-1", "x", monthly_quota=1, rate_per_minute=60)

    def test_rate_limit_enforced(self) -> None:
        for _ in range(3):
            self.meter.record("org-1", "x", monthly_quota=None, rate_per_minute=3)
        with self.assertRaises(RateLimitExceededError):
            self.meter.record("org-1", "x", monthly_quota=None, rate_per_minute=3)

    def test_unlimited_quota_reports_none_remaining(self) -> None:
        self.meter.record("org-1", "x", monthly_quota=None, rate_per_minute=60)
        report = self.meter.usage_report("org-1", monthly_quota=None)
        self.assertIsNone(report["calls_remaining"])


if __name__ == "__main__":
    unittest.main()
