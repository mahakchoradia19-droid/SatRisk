from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.config.settings import get_settings

try:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    REPORTLAB_AVAILABLE = True
except ModuleNotFoundError:
    REPORTLAB_AVAILABLE = False

LEVEL_HEX = {"low": "#1e8e3e", "moderate": "#f9ab00", "high": "#e8710a", "severe": "#d93025"}


def pdf_support_status() -> dict[str, Any]:
    return {
        "available": REPORTLAB_AVAILABLE,
        "hint": None if REPORTLAB_AVAILABLE else "Install reportlab (`pip install reportlab`) to enable PDF reports.",
    }


def save_asset_report_pdf(analysis: dict[str, Any]) -> Path:
    _require_reportlab()
    asset = analysis.get("asset", {})
    risk = analysis.get("risk", {})
    decision = analysis.get("decision", {})
    level = str(risk.get("level", "unknown"))

    styles = _styles()
    story = [
        Paragraph("Asset Risk Report", styles["title"]),
        Paragraph(f"{asset.get('asset_name', '')} &middot; {asset.get('asset_id', '')}", styles["subtitle"]),
        Spacer(1, 6 * mm),
        Paragraph(
            f"Risk score: <b>{risk.get('score', '—')}</b> &nbsp; Level: "
            f"<font color='{LEVEL_HEX.get(level, '#5f6368')}'><b>{level.upper()}</b></font>",
            styles["body"],
        ),
        Paragraph(
            f"Recommended action: <b>{str(decision.get('recommended_action', 'n/a')).replace('_', ' ')}</b> "
            f"&nbsp; Confidence: {decision.get('confidence', '—')}",
            styles["body"],
        ),
        Spacer(1, 4 * mm),
        Paragraph("Key risk drivers", styles["heading"]),
    ]
    for reason in risk.get("main_reasons", []) or ["No dominant risk driver identified."]:
        story.append(Paragraph(f"• {reason}", styles["body"]))

    story.append(Spacer(1, 4 * mm))
    story.append(Paragraph("Satellite-derived metrics", styles["heading"]))
    metric_rows = [["Metric", "Value"]] + [
        [key.replace("_", " ").capitalize(), f"{value:.4f}" if isinstance(value, float) else str(value)]
        for key, value in analysis.get("metrics", {}).items()
    ]
    story.append(_table(metric_rows))

    explanation = analysis.get("explanation", {})
    summary_text = explanation.get("summary") if isinstance(explanation, dict) else str(explanation)
    if summary_text:
        story.append(Spacer(1, 4 * mm))
        story.append(Paragraph("Explanation", styles["heading"]))
        story.append(Paragraph(str(summary_text), styles["body"]))

    story.append(Spacer(1, 8 * mm))
    story.append(Paragraph(_disclaimer(), styles["small"]))
    return _build(story, f"{asset.get('asset_id', 'asset')}_risk_report")


def save_portfolio_report_pdf(portfolio: dict[str, Any], snapshot: dict[str, Any]) -> Path:
    _require_reportlab()
    summary = snapshot.get("summary", {})
    styles = _styles()
    story = [
        Paragraph("Portfolio Risk Report", styles["title"]),
        Paragraph(
            f"{portfolio.get('name', '')} &middot; scanned {snapshot.get('scanned_at', '')}",
            styles["subtitle"],
        ),
        Spacer(1, 6 * mm),
        _table(
            [
                ["Assets analyzed", str(summary.get("asset_count", 0))],
                ["Total insured value", f"{summary.get('total_value', 0):,.0f}"],
                ["Value at high/severe risk", f"{summary.get('value_at_risk', 0):,.0f}"],
                ["Value-weighted risk score", str(summary.get("value_weighted_risk_score", 0))],
            ]
        ),
        Spacer(1, 4 * mm),
        Paragraph("Risk distribution", styles["heading"]),
        _table(
            [["Risk level", "Assets", "Exposed value"]]
            + [
                [
                    level.title(),
                    str(summary.get("risk_level_counts", {}).get(level, 0)),
                    f"{summary.get('value_by_risk_level', {}).get(level, 0):,.0f}",
                ]
                for level in ("severe", "high", "moderate", "low")
            ]
        ),
        Spacer(1, 4 * mm),
        Paragraph("Top risk assets", styles["heading"]),
        _table(
            [["Asset", "Score", "Level", "Value"]]
            + [
                [
                    str(item.get("asset_name", "")),
                    str(item.get("risk_score", "")),
                    str(item.get("risk_level", "")).upper(),
                    f"{item.get('value', 0):,.0f}",
                ]
                for item in summary.get("top_risks", [])
            ]
        ),
        Spacer(1, 8 * mm),
        Paragraph(_disclaimer(), styles["small"]),
    ]
    return _build(story, f"{snapshot.get('portfolio_id', 'portfolio')}_portfolio_report")


def _require_reportlab() -> None:
    if not REPORTLAB_AVAILABLE:
        raise RuntimeError(
            "PDF reports need reportlab. Install it with `pip install reportlab`, "
            "or use the HTML report endpoints which have no extra dependencies."
        )


def _styles() -> dict[str, Any]:
    base = getSampleStyleSheet()
    return {
        "title": base["Title"],
        "subtitle": ParagraphStyle("subtitle", parent=base["Normal"], textColor=colors.HexColor("#5f6368"), fontSize=11),
        "heading": base["Heading2"],
        "body": base["Normal"],
        "small": ParagraphStyle("small", parent=base["Normal"], textColor=colors.HexColor("#5f6368"), fontSize=8),
    }


def _table(rows: list[list[str]]) -> Any:
    table = Table(rows, hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("LINEBELOW", (0, 0), (-1, 0), 0.75, colors.HexColor("#5f6368")),
                ("LINEBELOW", (0, 1), (-1, -1), 0.25, colors.HexColor("#e0e0e0")),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return table


def _build(story: list[Any], name: str) -> Path:
    export_dir = Path(get_settings().export_dir)
    export_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = export_dir / f"{name}_{stamp}.pdf"
    document = SimpleDocTemplate(str(path), pagesize=A4, title=name)
    document.build(story)
    return path


def _disclaimer() -> str:
    return (
        "This report is generated from satellite-derived signals and statistical models. "
        "It is decision support, not a substitute for on-site inspection."
    )
