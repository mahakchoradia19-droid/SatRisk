from __future__ import annotations

import tempfile
import unittest

from app.monitoring.alerts import AlertStore
from app.monitoring.scheduler import MonitoringScheduler
from app.portfolio.models import new_portfolio, parse_portfolio_csv
from app.portfolio.store import PortfolioStore

SAMPLE_CSV = """asset_id,asset_name,latitude,longitude,value
wh-001,Mumbai Warehouse,19.03,72.83,2500000
"""


class MonitoringTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = PortfolioStore(data_dir=self._tmp.name)
        self.alerts = AlertStore(data_dir=self._tmp.name, webhook_url=None)
        self.scheduler = MonitoringScheduler(
            store=self.store,
            alerts=self.alerts,
            interval_seconds=3600,
            score_delta_threshold=10,
        )
        self.portfolio = new_portfolio("Monitored", "org-test", parse_portfolio_csv(SAMPLE_CSV))
        self.portfolio.monitoring_enabled = True
        self.store.save(self.portfolio)

    def tearDown(self) -> None:
        self.scheduler.stop()
        self._tmp.cleanup()

    def test_first_scan_creates_snapshot_without_alerts(self) -> None:
        result = self.scheduler.scan_portfolio(self.portfolio)
        self.assertEqual(result["alerts_raised"], 0)
        self.assertIsNotNone(self.store.latest_snapshot(self.portfolio.portfolio_id))

    def test_repeat_scan_of_deterministic_pipeline_raises_no_alerts(self) -> None:
        self.scheduler.scan_portfolio(self.portfolio)
        result = self.scheduler.scan_portfolio(self.portfolio)
        self.assertEqual(result["changes_detected"], 0)
        self.assertEqual(result["alerts_raised"], 0)

    def test_score_jump_raises_alert_and_persists_it(self) -> None:
        self.scheduler.scan_portfolio(self.portfolio)
        snapshot = self.store.latest_snapshot(self.portfolio.portfolio_id)
        snapshot["assets"][0]["risk_score"] = max(0, snapshot["assets"][0]["risk_score"] - 50)
        snapshot["assets"][0]["risk_level"] = "low"
        self.store.save_snapshot(self.portfolio.portfolio_id, snapshot)

        result = self.scheduler.scan_portfolio(self.portfolio)
        self.assertGreaterEqual(result["alerts_raised"], 1)
        stored = self.alerts.list(portfolio_id=self.portfolio.portfolio_id)
        self.assertGreaterEqual(len(stored), 1)
        self.assertIn("Risk for", stored[0]["message"])

    def test_small_score_change_below_threshold_is_not_alert_worthy(self) -> None:
        self.assertFalse(
            self.scheduler._is_alert_worthy(
                {
                    "change_type": "risk_change",
                    "previous_level": "moderate",
                    "current_level": "moderate",
                    "score_delta": 3,
                }
            )
        )
        self.assertTrue(
            self.scheduler._is_alert_worthy(
                {
                    "change_type": "risk_change",
                    "previous_level": "moderate",
                    "current_level": "high",
                    "score_delta": 3,
                }
            )
        )

    def test_run_cycle_scans_only_monitoring_enabled_portfolios(self) -> None:
        silent = new_portfolio("Silent", "org-test", parse_portfolio_csv(SAMPLE_CSV))
        self.store.save(silent)
        cycle = self.scheduler.run_cycle()
        self.assertEqual(cycle["portfolios_scanned"], 1)

    def test_alert_acknowledgement(self) -> None:
        alert = self.alerts.create(
            "org-test",
            self.portfolio.portfolio_id,
            "Monitored",
            {
                "asset_id": "wh-001",
                "asset_name": "Mumbai Warehouse",
                "change_type": "risk_change",
                "previous_score": 40,
                "current_score": 80,
                "previous_level": "moderate",
                "current_level": "severe",
                "score_delta": 40,
            },
        )
        acknowledged = self.alerts.acknowledge(alert["alert_id"])
        self.assertTrue(acknowledged["acknowledged"])
        unack = self.alerts.list(include_acknowledged=False)
        self.assertEqual(len(unack), 0)


if __name__ == "__main__":
    unittest.main()
