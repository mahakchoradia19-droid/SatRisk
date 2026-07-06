from __future__ import annotations

import html
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.config.settings import get_settings

LEVEL_COLORS = {
    "low": "#1e8e3e",
    "moderate": "#f9ab00",
    "high": "#e8710a",
    "severe": "#d93025",
}

_DISCLAIMER = (
    "This report is generated from satellite-derived signals and statistical models. "
    "It is decision support, not a substitute for on-site inspection. Scores reflect "
    "conditions observed in the analyzed imagery window."
)


def build_asset_report_html(analysis: dict[str, Any]) -> str:
    """Render a single-asset underwriting report as a self-contained HTML document."""
    asset = analysis.get("asset", {})
    risk = analysis.get("risk", {})
    decision = analysis.get("decision", {})
    metrics = analysis.get("metrics", {})
    run = analysis.get("run", {})
    level = str(risk.get("level", "unknown"))

    reasons_html = "".join(f"<li>{html.escape(str(reason))}</li>" for reason in risk.get("main_reasons", []))
    watch_html = "".join(f"<li>{html.escape(str(item))}</li>" for item in decision.get("watch_items", []))
    metrics_rows = "".join(
        f"<tr><td>{html.escape(_metric_label(key))}</td><td class='num'>{_fmt(value)}</td></tr>"
        for key, value in metrics.items()
    )

    body = f"""
    <h1>Asset Risk Report</h1>
    <p class="subtitle">{html.escape(str(asset.get("asset_name", "")))} &middot; {html.escape(str(asset.get("asset_id", "")))}</p>
    <div class="scorecard">
      <div class="score" style="border-color:{_level_color(level)}">
        <span class="score-value">{html.escape(str(risk.get("score", "—")))}</span>
        <span class="score-label" style="color:{_level_color(level)}">{html.escape(level.upper())}</span>
      </div>
      <div class="decision">
        <p><strong>Recommended action:</strong> {html.escape(str(decision.get("recommended_action", "n/a")).replace("_", " "))}</p>
        <p><strong>Model confidence:</strong> {_fmt(decision.get("confidence"))}</p>
        <p><strong>Analysis mode:</strong> {html.escape(str(asset.get("analysis_mode", "demo")))}</p>
        <p><strong>Generated:</strong> {html.escape(str(run.get("generated_at", "")))}</p>
      </div>
    </div>
    {_findings_section(analysis.get("findings", []))}
    <h2>Key risk drivers</h2>
    <ul>{reasons_html or "<li>No dominant risk driver identified.</li>"}</ul>
    <h2>Watch items</h2>
    <ul>{watch_html or "<li>None.</li>"}</ul>
    {_imagery_section(analysis.get("imagery", {}))}
    {_frequency_section(analysis.get("flood_frequency", {}))}
    {_terrain_section(analysis.get("terrain", {}))}
    {_financial_section(analysis.get("financial", {}))}
    {_history_section(analysis.get("history", {}))}
    <h2>Satellite-derived metrics</h2>
    <table><thead><tr><th>Metric</th><th class="num">Value</th></tr></thead><tbody>{metrics_rows}</tbody></table>
    <h2>Explanation</h2>
    <p>{html.escape(str(analysis.get("explanation", {}).get("summary", analysis.get("explanation", ""))))}</p>
    {_methodology_section(analysis)}
    """
    return _wrap_document(f"Asset Risk Report — {asset.get('asset_name', '')}", body)


def build_portfolio_report_html(portfolio: dict[str, Any], snapshot: dict[str, Any]) -> str:
    """Render a portfolio-level risk report from the latest batch-analysis snapshot."""
    summary = snapshot.get("summary", {})
    level_counts = summary.get("risk_level_counts", {})
    value_by_level = summary.get("value_by_risk_level", {})

    distribution_rows = "".join(
        f"<tr><td><span class='dot' style='background:{_level_color(level)}'></span>{html.escape(level.title())}</td>"
        f"<td class='num'>{level_counts.get(level, 0)}</td>"
        f"<td class='num'>{_fmt_money(value_by_level.get(level, 0))}</td></tr>"
        for level in ("severe", "high", "moderate", "low")
    )
    top_rows = "".join(
        f"<tr><td>{html.escape(str(item.get('asset_name', '')))}</td>"
        f"<td>{html.escape(str(item.get('asset_id', '')))}</td>"
        f"<td class='num'>{item.get('risk_score', '')}</td>"
        f"<td><span class='badge' style='background:{_level_color(str(item.get('risk_level', '')))}'>"
        f"{html.escape(str(item.get('risk_level', '')).upper())}</span></td>"
        f"<td class='num'>{_fmt_money(item.get('value', 0))}</td></tr>"
        for item in summary.get("top_risks", [])
    )
    failures = snapshot.get("failures", [])
    failures_html = (
        "<h2>Failed analyses</h2><ul>"
        + "".join(
            f"<li>{html.escape(str(f.get('asset_id', '')))}: {html.escape(str(f.get('error', '')))}</li>"
            for f in failures
        )
        + "</ul>"
        if failures
        else ""
    )

    body = f"""
    <h1>Portfolio Risk Report</h1>
    <p class="subtitle">{html.escape(str(portfolio.get("name", "")))} &middot; {html.escape(str(snapshot.get("portfolio_id", "")))}
    &middot; scanned {html.escape(str(snapshot.get("scanned_at", "")))}</p>
    <div class="kpis">
      <div class="kpi"><span class="kpi-value">{summary.get("asset_count", 0)}</span><span class="kpi-label">Assets analyzed</span></div>
      <div class="kpi"><span class="kpi-value">{_fmt_money(summary.get("total_value", 0))}</span><span class="kpi-label">Total insured value</span></div>
      <div class="kpi"><span class="kpi-value" style="color:{LEVEL_COLORS['severe']}">{_fmt_money(summary.get("value_at_risk", 0))}</span><span class="kpi-label">Value at high/severe risk</span></div>
      <div class="kpi"><span class="kpi-value">{summary.get("value_weighted_risk_score", 0)}</span><span class="kpi-label">Value-weighted risk score</span></div>
    </div>
    <h2>Risk distribution</h2>
    <table><thead><tr><th>Risk level</th><th class="num">Assets</th><th class="num">Exposed value</th></tr></thead>
    <tbody>{distribution_rows}</tbody></table>
    <h2>Top risk assets</h2>
    <table><thead><tr><th>Asset</th><th>ID</th><th class="num">Score</th><th>Level</th><th class="num">Value</th></tr></thead>
    <tbody>{top_rows or "<tr><td colspan='5'>No assets analyzed.</td></tr>"}</tbody></table>
    {failures_html}
    """
    return _wrap_document(f"Portfolio Risk Report — {portfolio.get('name', '')}", body)


def save_report_html(html_text: str, name: str) -> Path:
    export_dir = Path(get_settings().export_dir)
    export_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = export_dir / f"{name}_{stamp}.html"
    path.write_text(html_text, encoding="utf-8")
    return path


def save_report_text(text: str, name: str) -> Path:
    export_dir = Path(get_settings().export_dir)
    export_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = export_dir / f"{name}_{stamp}.md"
    path.write_text(text, encoding="utf-8")
    return path


def _findings_section(findings: list[dict[str, str]]) -> str:
    if not findings:
        return ""
    items = "".join(
        f'<div class="finding"><h3>{index + 1}. {html.escape(str(finding.get("title", "")))}</h3>'
        f'<p>{html.escape(str(finding.get("detail", "")))}</p></div>'
        for index, finding in enumerate(findings)
    )
    return f"<h2>Key findings</h2>{items}"


def _frequency_section(frequency: dict[str, Any]) -> str:
    if not frequency or "error" in frequency or not frequency.get("observation_count"):
        return ""
    classification = frequency.get("pixel_classification", {})
    class_rows = "".join(
        f"<tr><td><span class='dot' style='background:{color}'></span>{html.escape(label)}</td>"
        f"<td class='num'>{classification.get(key, 0):.1%}</td><td>{html.escape(meaning)}</td></tr>"
        for key, label, color, meaning in (
            ("permanent_water_fraction", "Permanent water", "#1565c0", "Wet in ≥75% of observations: sea, rivers, lakes. Excluded from flood detection."),
            ("seasonal_water_fraction", "Seasonal water", "#e8710a", "Wet in 25–75%: monsoon wetlands, intertidal zones."),
            ("occasional_water_fraction", "Occasionally flooded", "#f9ab00", "Wet in 5–25%: land that floods in wet years."),
            ("dry_land_fraction", "Dry land", "#1e8e3e", "Wet in <5% of observations."),
        )
    )
    observations = frequency.get("observations", [])
    obs_rows = "".join(
        f"<tr><td>{html.escape(str(obs.get('datetime', ''))[:10])}</td>"
        f"<td class='num'>{obs.get('wet_fraction', 0):.1%}</td>"
        f"<td class='num'>{obs.get('land_flood_ratio', 0):.1%}</td>"
        f"<td class='num'>{obs.get('cloud_fraction', 0):.0%}</td></tr>"
        for obs in observations
    )
    flood_years = frequency.get("flood_years", [])
    return f"""
    <h2>Empirical flood history ({html.escape(str(frequency.get("archive_start", "")))} → {html.escape(str(frequency.get("archive_end", "")))})</h2>
    <p>Built from <strong>{frequency.get("observation_count", 0)} real satellite observations</strong> of this
    exact location. Each pixel is classified by how often it has actually been observed under water,
    which separates permanent water bodies from genuine flood-prone land.</p>
    <div class="kpis">
      <div class="kpi"><span class="kpi-value">{frequency.get("empirical_annual_flood_probability", 0):.0%}</span>
      <span class="kpi-label">Empirical annual flood probability</span></div>
      <div class="kpi"><span class="kpi-value">{len(flood_years)}</span>
      <span class="kpi-label">Flood years observed{(" (" + ", ".join(flood_years) + ")") if flood_years else ""}</span></div>
      <div class="kpi"><span class="kpi-value">{frequency.get("land_flood_prone_fraction", 0):.0%}</span>
      <span class="kpi-label">Of land observed flooded at least occasionally</span></div>
    </div>
    <table><thead><tr><th>Surface class</th><th class="num">Share of area</th><th>Meaning</th></tr></thead>
    <tbody>{class_rows}</tbody></table>
    <details><summary>All {len(observations)} observations</summary>
    <table><thead><tr><th>Date</th><th class="num">Wet (all)</th><th class="num">Wet (land only)</th><th class="num">Cloud</th></tr></thead>
    <tbody>{obs_rows}</tbody></table></details>
    """


def _terrain_section(terrain: dict[str, Any]) -> str:
    if not terrain or "error" in terrain:
        return ""
    elevation = terrain.get("elevation_m", {})
    return f"""
    <h2>Terrain analysis</h2>
    <p class="subtitle">{html.escape(str(terrain.get("source", "")))}</p>
    <div class="kpis">
      <div class="kpi"><span class="kpi-value">{elevation.get("mean", "—")} m</span><span class="kpi-label">Mean elevation ({elevation.get("min", "—")}–{elevation.get("max", "—")} m)</span></div>
      <div class="kpi"><span class="kpi-value">{terrain.get("near_sea_level_fraction", 0):.0%}</span><span class="kpi-label">Within 2 m of sea level</span></div>
      <div class="kpi"><span class="kpi-value">{terrain.get("low_lying_fraction", 0):.0%}</span><span class="kpi-label">Low pockets where runoff collects</span></div>
      <div class="kpi"><span class="kpi-value">{terrain.get("mean_slope_percent", 0)}%</span><span class="kpi-label">Mean slope</span></div>
    </div>
    <p>{html.escape(str(terrain.get("drainage_assessment", "")))}</p>
    """


def _financial_section(financial: dict[str, Any]) -> str:
    if not financial:
        return ""
    assumptions = "".join(f"<li>{html.escape(str(item))}</li>" for item in financial.get("assumptions", []))
    return f"""
    <h2>Financial exposure (indicative)</h2>
    <div class="kpis">
      <div class="kpi"><span class="kpi-value">{_fmt_money(financial.get("expected_annual_loss"))}</span>
      <span class="kpi-label">Expected annual loss ({financial.get("loss_to_value_ratio", 0):.2%} of value)</span></div>
      <div class="kpi"><span class="kpi-value" style="color:{LEVEL_COLORS["severe"]}">{_fmt_money(financial.get("probable_maximum_loss"))}</span>
      <span class="kpi-label">Probable maximum loss (severe event)</span></div>
      <div class="kpi"><span class="kpi-value">{_fmt_money(financial.get("premium_indication_annual"))}</span>
      <span class="kpi-label">Indicative annual premium</span></div>
      <div class="kpi"><span class="kpi-value">{_fmt_money(financial.get("ten_year_expected_loss"))}</span>
      <span class="kpi-label">10-year expected loss</span></div>
    </div>
    <details><summary>Assumptions (audit trail)</summary><ul>{assumptions}</ul></details>
    """


def _methodology_section(analysis: dict[str, Any]) -> str:
    if analysis.get("asset", {}).get("analysis_mode") != "deep-live":
        return ""
    return """
    <h2>Methodology</h2>
    <ul>
      <li><strong>Imagery:</strong> real Sentinel-2 Level-2A scenes (10 m resolution, ESA Copernicus programme),
      selected per time window by actual cloud cover over this AOI, not tile-level metadata.</li>
      <li><strong>Cloud masking:</strong> per-pixel, using the Sentinel-2 scene classification layer;
      cloudy pixels are excluded from every statistic.</li>
      <li><strong>Water detection:</strong> NDWI (normalized difference of green and near-infrared reflectance)
      with a per-scene adaptive Otsu threshold clamped to a physically plausible range.</li>
      <li><strong>Permanent water vs flood:</strong> pixels wet in ≥75% of multi-year observations are classified
      as permanent water and excluded from flood metrics; flooding is only counted on land.</li>
      <li><strong>Flood probability:</strong> empirical — the share of observed years with meaningful water
      on non-permanent land, taken directly from the satellite record.</li>
      <li><strong>Terrain:</strong> Copernicus GLO-30 digital elevation model; low pockets, sea-level proximity,
      and slope-based drainage assessment.</li>
      <li><strong>Financials:</strong> expected annual loss = observed flood probability × damage ratio × asset value,
      with terrain and asset-category adjustments; assumptions listed above.</li>
    </ul>
    """


def _imagery_section(imagery: dict[str, Any]) -> str:
    """Embed the real true-color satellite images when the analysis carries them."""
    if not imagery or not imagery.get("after_image"):
        return ""
    panels = []
    for key, label in (
        ("before_image", "Before"),
        ("after_image", "After"),
        ("after_image_flood_overlay", "After — detected new water (red)"),
        ("water_occurrence_heatmap", "Water occurrence — permanent water (blue), flood-prone land (yellow→red)"),
    ):
        data_uri = imagery.get(key)
        if data_uri:
            panels.append(
                f'<figure class="sat"><img src="{data_uri}" alt="{html.escape(label)}">'
                f"<figcaption>{html.escape(label)}</figcaption></figure>"
            )
    note = imagery.get("note")
    note_html = f'<p class="subtitle">{html.escape(str(note))}</p>' if note else ""
    legend_html = ""
    if imagery.get("legend"):
        rows = "".join(
            f"<li><strong>{html.escape(str(item.get('marking', '')))}</strong> — "
            f"{html.escape(str(item.get('meaning', '')))}</li>"
            for item in imagery["legend"]
        )
        legend_html = f"<h3>What the markings mean</h3><ul>{rows}</ul>"
    return (
        f'<h2>Satellite imagery of this location</h2>{note_html}'
        f'<div class="sat-row">{"".join(panels)}</div>{legend_html}'
    )


def _history_section(history: dict[str, Any]) -> str:
    """Embed the historical archive timeline chart and trend table when present."""
    points = history.get("points") if isinstance(history, dict) else None
    if not points or len(points) < 2:
        return ""
    from app.imagery.timeseries import render_timeseries_svg

    trend_rows = "".join(
        f"<tr><td>{html.escape(name)}</td><td class='num'>{stats.get('mean')}</td>"
        f"<td class='num'>{stats.get('latest')}</td><td>{html.escape(str(stats.get('direction')))}</td>"
        f"<td class='num'>{stats.get('latest_z_score')}"
        f"{' ⚠️' if stats.get('latest_is_anomaly') else ''}</td></tr>"
        for name, stats in (
            ("NDWI (water)", history.get("trends", {}).get("ndwi", {})),
            ("NDVI (vegetation)", history.get("trends", {}).get("ndvi", {})),
            ("NDBI (built-up)", history.get("trends", {}).get("ndbi", {})),
        )
    )
    return f"""
    <h2>Historical timeline ({html.escape(str(history.get("archive_start", "")))} → {html.escape(str(history.get("archive_end", "")))})</h2>
    <p class="subtitle">{history.get("scenes_analyzed", 0)} real archive scenes analyzed
    out of {history.get("scenes_found", 0)} found.</p>
    {render_timeseries_svg(history)}
    <table><thead><tr><th>Index</th><th class="num">Historical mean</th><th class="num">Latest</th>
    <th>Trend</th><th class="num">Latest z-score</th></tr></thead><tbody>{trend_rows}</tbody></table>
    """


def _wrap_document(title: str, body: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{html.escape(title)}</title>
<style>
  body {{ font-family: -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; color: #202124;
         max-width: 860px; margin: 40px auto; padding: 0 24px; line-height: 1.55; }}
  h1 {{ margin-bottom: 4px; }}
  h2 {{ margin-top: 32px; border-bottom: 1px solid #e0e0e0; padding-bottom: 6px; }}
  .subtitle {{ color: #5f6368; margin-top: 0; }}
  .scorecard {{ display: flex; gap: 28px; align-items: center; margin: 24px 0; }}
  .score {{ border: 4px solid; border-radius: 12px; padding: 18px 26px; text-align: center; min-width: 110px; }}
  .score-value {{ display: block; font-size: 44px; font-weight: 700; }}
  .score-label {{ font-weight: 700; letter-spacing: 1px; }}
  .decision p {{ margin: 4px 0; }}
  .kpis {{ display: flex; gap: 16px; flex-wrap: wrap; margin: 24px 0; }}
  .kpi {{ flex: 1; min-width: 160px; background: #f8f9fa; border-radius: 10px; padding: 16px; }}
  .kpi-value {{ display: block; font-size: 26px; font-weight: 700; }}
  .kpi-label {{ color: #5f6368; font-size: 13px; }}
  table {{ border-collapse: collapse; width: 100%; }}
  th, td {{ text-align: left; padding: 8px 12px; border-bottom: 1px solid #eee; }}
  th.num, td.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  .badge {{ color: #fff; border-radius: 4px; padding: 2px 8px; font-size: 12px; font-weight: 700; }}
  .dot {{ display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 8px; }}
  .disclaimer {{ margin-top: 48px; padding: 14px 16px; background: #f8f9fa; border-left: 4px solid #dadce0;
                 color: #5f6368; font-size: 13px; }}
  .sat-row {{ display: flex; gap: 12px; flex-wrap: wrap; }}
  .sat {{ margin: 0; flex: 1; min-width: 220px; }}
  .sat img {{ width: 100%; border-radius: 8px; border: 1px solid #e0e0e0; }}
  .sat figcaption {{ color: #5f6368; font-size: 12px; margin-top: 4px; text-align: center; }}
  .finding {{ background: #f8f9fa; border-left: 4px solid #1a73e8; border-radius: 0 8px 8px 0;
              padding: 12px 16px; margin: 12px 0; }}
  .finding h3 {{ margin: 0 0 6px; font-size: 15px; }}
  .finding p {{ margin: 0; }}
  details {{ margin: 12px 0; }}
  details summary {{ cursor: pointer; color: #1a73e8; }}
</style>
</head>
<body>
{body}
<div class="disclaimer">{html.escape(_DISCLAIMER)}</div>
</body>
</html>
"""


def _level_color(level: str) -> str:
    return LEVEL_COLORS.get(level, "#5f6368")


def _metric_label(key: str) -> str:
    return key.replace("_", " ").capitalize()


def _fmt(value: Any) -> str:
    if isinstance(value, float):
        return f"{value:.4f}"
    return html.escape(str(value)) if value is not None else "—"


def _fmt_money(value: Any) -> str:
    try:
        return f"{float(value):,.0f}"
    except (TypeError, ValueError):
        return "—"
