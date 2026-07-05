from __future__ import annotations

import unittest

from app.pipeline.analysis import run_asset_risk_analysis
from app.portfolio.models import new_portfolio, parse_portfolio_csv
from app.portfolio.service import run_portfolio_analysis, summarize_portfolio
from app.portfolio.store import PortfolioStore
from app.reports.html_report import build_asset_report_html, build_portfolio_report_html
from app.reports.pdf_report import pdf_support_status

import tempfile

SAMPLE_CSV = """asset_id,asset_name,latitude,longitude,value
wh-001,Mumbai Warehouse,19.03,72.83,2500000
wh-002,Chennai Depot,13.08,80.27,1200000
"""


class AssetReportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.analysis = run_asset_risk_analysis({"asset_id": "rep-1", "asset_name": "Report Asset"})

    def test_asset_report_contains_score_level_and_disclaimer(self) -> None:
        html_text = build_asset_report_html(self.analysis)
        self.assertIn("Asset Risk Report", html_text)
        self.assertIn("Report Asset", html_text)
        self.assertIn(str(self.analysis["risk"]["score"]), html_text)
        self.assertIn(self.analysis["risk"]["level"].upper(), html_text)
        self.assertIn("decision support", html_text)

    def test_asset_report_escapes_html_in_names(self) -> None:
        self.analysis["asset"]["asset_name"] = "<script>alert(1)</script>"
        html_text = build_asset_report_html(self.analysis)
        self.assertNotIn("<script>alert(1)</script>", html_text)
        self.assertIn("&lt;script&gt;", html_text)


class PortfolioReportTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        store = PortfolioStore(data_dir=self._tmp.name)
        self.portfolio = new_portfolio("Report Portfolio", "org-test", parse_portfolio_csv(SAMPLE_CSV))
        store.save(self.portfolio)
        self.snapshot = run_portfolio_analysis(self.portfolio, store=store)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_portfolio_report_contains_kpis_and_top_risks(self) -> None:
        html_text = build_portfolio_report_html(self.portfolio.to_dict(include_assets=False), self.snapshot)
        self.assertIn("Portfolio Risk Report", html_text)
        self.assertIn("Report Portfolio", html_text)
        self.assertIn("Total insured value", html_text)
        self.assertIn("Mumbai Warehouse", html_text)

    def test_portfolio_report_shows_failures_section_when_present(self) -> None:
        self.snapshot["failures"] = [{"asset_id": "bad-1", "error": "synthetic error"}]
        html_text = build_portfolio_report_html(self.portfolio.to_dict(include_assets=False), self.snapshot)
        self.assertIn("Failed analyses", html_text)
        self.assertIn("synthetic error", html_text)

    def test_summary_handles_empty_portfolio(self) -> None:
        summary = summarize_portfolio([])
        html_text = build_portfolio_report_html({"name": "Empty"}, {"summary": summary})
        self.assertIn("No assets analyzed", html_text)


class PdfSupportTests(unittest.TestCase):
    def test_pdf_support_status_reports_availability(self) -> None:
        status = pdf_support_status()
        self.assertIn("available", status)
        if not status["available"]:
            self.assertIn("reportlab", status["hint"])


if __name__ == "__main__":
    unittest.main()
