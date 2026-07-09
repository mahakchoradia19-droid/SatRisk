/* GeoRisk Copilot dashboard — vanilla JS, no build step. */
"use strict";

const $ = (id) => document.getElementById(id);

const EXAMPLE_CSV = `asset_id,asset_name,latitude,longitude,buffer_km,value,category
wh-mumbai-01,Mumbai Bhiwandi Warehouse,19.2967,73.0631,1.5,2500000,warehouse
br-mumbai-02,Mumbai Kurla Branch,19.0726,72.8845,0.8,900000,branch
wh-chennai-01,Chennai Ennore Depot,13.2146,80.3204,1.0,1200000,depot
wh-kolkata-01,Kolkata Howrah Hub,22.5958,88.2636,2.0,3400000,hub
wh-guwahati-01,Guwahati Riverside Warehouse,26.1445,91.7362,1.2,1800000,warehouse
wh-bengaluru-01,Bengaluru Plateau DC,12.9716,77.5946,1.5,4100000,hub
br-jaipur-01,Jaipur Dry-Zone Branch,26.9124,75.7873,0.8,700000,branch
wh-nagpur-01,Nagpur Inland Warehouse,21.1458,79.0882,1.2,1500000,warehouse`;

const LEVEL_COLORS = { low: "#1e8e3e", moderate: "#f9ab00", high: "#e8710a", severe: "#d93025" };
const LEVELS = ["severe", "high", "moderate", "low"];

const VERDICTS = {
  severe: "Severe flood exposure — treat as a decline-or-reprice case and inspect before committing.",
  high: "High flood exposure — send for manual underwriting review before you lend, insure, or lease.",
  moderate: "Moderate exposure — acceptable on standard terms, but keep it monitored.",
  low: "Low exposure — no satellite-derived flood warning at this site.",
};

let selectedPortfolioId = null;
const maps = {};

function levelFromScore(score) {
  if (score >= 80) return "severe";
  if (score >= 60) return "high";
  if (score >= 35) return "moderate";
  return "low";
}

function verdictText(level, floodProbability) {
  const base = VERDICTS[level] || "";
  if (floodProbability !== null && floodProbability !== undefined) {
    return `${base} Observed flooding in about ${Math.round(floodProbability * 100)}% of years on record.`;
  }
  return base;
}

function centroidOfAoi(aoi) {
  try {
    const ring = aoi.coordinates[0].slice(0, -1);
    const lon = ring.reduce((sum, point) => sum + point[0], 0) / ring.length;
    const lat = ring.reduce((sum, point) => sum + point[1], 0) / ring.length;
    return [lat, lon];
  } catch (_) { return null; }
}

/* Recreate a Leaflet map in `id`; returns null if Leaflet unavailable (offline). */
function makeMap(id, center, zoom) {
  if (!window.L) return null;
  if (maps[id]) { maps[id].remove(); delete maps[id]; }
  const map = window.L.map(id, { scrollWheelZoom: false }).setView(center, zoom);
  window.L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 18, attribution: "© OpenStreetMap",
  }).addTo(map);
  maps[id] = map;
  setTimeout(() => map.invalidateSize(), 60);
  return map;
}

/* ------------------------------------------------------------------ helpers */

function apiKey() {
  return localStorage.getItem("georisk_api_key") || "";
}

async function api(path, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  const key = apiKey();
  if (key) headers["X-API-Key"] = key;
  const response = await fetch(path, { ...options, headers });
  let body = null;
  try { body = await response.json(); } catch (_) { /* non-JSON */ }
  if (!response.ok) {
    const detail = body && body.detail ? body.detail : `${response.status} ${response.statusText}`;
    throw new Error(detail);
  }
  return body;
}

function setStatus(message, isError = false) {
  const line = $("status-line");
  line.textContent = message;
  line.classList.toggle("status-error", isError);
}

function money(value) {
  if (value === null || value === undefined) return "—";
  return Number(value).toLocaleString(undefined, { maximumFractionDigits: 0 });
}

function pct(value, digits = 0) {
  if (value === null || value === undefined) return "—";
  return `${(Number(value) * 100).toFixed(digits)}%`;
}

function esc(text) {
  const div = document.createElement("div");
  div.textContent = String(text ?? "");
  return div.innerHTML;
}

function info(tip) {
  return ` <span class="info" title="${esc(tip)}">ⓘ</span>`;
}

function kpi(value, label, color, tip) {
  const labelHtml = tip ? label + info(tip) : label;
  return `<div class="kpi"><span class="kpi-value"${color ? ` style="color:${color}"` : ""}>${value}</span><span class="kpi-label">${labelHtml}</span></div>`;
}

function levelBadge(level) {
  const color = LEVEL_COLORS[level] || "#5f6368";
  return `<span class="badge" style="background:${color}">${esc(String(level || "?").toUpperCase())}</span>`;
}

function aoiFromPoint(lat, lon, bufferKm) {
  const latDelta = bufferKm / 111.32;
  const lonDelta = bufferKm / (111.32 * Math.max(0.1, Math.abs(Math.cos((lat * Math.PI) / 180))));
  return {
    type: "Polygon",
    coordinates: [[
      [lon - lonDelta, lat - latDelta],
      [lon + lonDelta, lat - latDelta],
      [lon + lonDelta, lat + latDelta],
      [lon - lonDelta, lat + latDelta],
      [lon - lonDelta, lat - latDelta],
    ]],
  };
}

function openHtmlReport(html) {
  const blob = new Blob([html], { type: "text/html" });
  window.open(URL.createObjectURL(blob), "_blank");
}

/* ------------------------------------------------------------------ tabs & settings */

document.querySelectorAll(".tab").forEach((button) => {
  button.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((tab) => tab.classList.remove("active"));
    button.classList.add("active");
    document.querySelectorAll(".tab-panel").forEach((panel) => panel.classList.add("hidden"));
    $(`tab-${button.dataset.tab}`).classList.remove("hidden");
    if (button.dataset.tab === "alerts") refreshAlertsTab();
    if (button.dataset.tab === "deep") renderDeepMap();
  });
});

$("toggle-settings").addEventListener("click", () => $("settings").classList.toggle("hidden"));
$("api-key").value = apiKey();
$("api-key").addEventListener("change", () => {
  localStorage.setItem("georisk_api_key", $("api-key").value.trim());
  checkConnection();
});

async function checkConnection() {
  const pill = $("conn-status");
  try {
    const health = await api("/health");
    const needsKey = health.auth && health.auth.api_key_required;
    pill.textContent = needsKey && !apiKey() ? "API key required" : "connected";
    pill.className = `pill ${needsKey && !apiKey() ? "pill-warn" : "pill-ok"}`;
  } catch (error) {
    pill.textContent = "offline";
    pill.className = "pill pill-err";
  }
}

/* ------------------------------------------------------------------ portfolio tab */

$("pf-example").addEventListener("click", () => { $("pf-csv").value = EXAMPLE_CSV; });

$("pf-create").addEventListener("click", async () => {
  const name = $("pf-name").value.trim();
  const csv = $("pf-csv").value.trim();
  if (!name || !csv) { setStatus("Give the portfolio a name and paste asset rows first.", true); return; }
  try {
    setStatus("Creating portfolio…");
    const created = await api("/api/portfolios", { method: "POST", body: JSON.stringify({ name, csv }) });
    setStatus(`Portfolio "${created.portfolio_id}" created with ${created.asset_count} assets. Now press Scan now.`);
    selectedPortfolioId = created.portfolio_id;
    await refreshPortfolios();
  } catch (error) { setStatus(`Could not create portfolio: ${error.message}`, true); }
});

async function refreshPortfolios() {
  try {
    const portfolios = await api("/api/portfolios");
    const box = $("pf-list");
    if (!portfolios.length) {
      box.innerHTML = '<p class="hint">No portfolios yet — create one on the left.</p>';
      return;
    }
    box.innerHTML = portfolios.map((portfolio) => `
      <div class="pf-item ${portfolio.portfolio_id === selectedPortfolioId ? "selected" : ""}" data-id="${portfolio.portfolio_id}">
        <div class="pf-item-head">
          <strong>${esc(portfolio.name)}</strong>
          ${portfolio.monitoring_enabled ? '<span class="pill pill-ok">monitoring</span>' : ""}
        </div>
        <div class="hint">${portfolio.asset_count} assets · value ${money(portfolio.total_value)} · mode ${esc(portfolio.analysis_mode)}</div>
        <div class="row">
          <button data-action="scan" type="button">Scan now</button>
          <button data-action="report" class="ghost" type="button">Report</button>
          <button data-action="monitor" class="ghost" type="button">${portfolio.monitoring_enabled ? "Stop monitoring" : "Monitor"}</button>
          <button data-action="delete" class="ghost danger" type="button">Delete</button>
        </div>
      </div>`).join("");

    box.querySelectorAll(".pf-item").forEach((item) => {
      const id = item.dataset.id;
      item.addEventListener("click", () => { selectedPortfolioId = id; loadSnapshot(id); });
      item.querySelectorAll("button").forEach((button) => {
        button.addEventListener("click", (event) => {
          event.stopPropagation();
          selectedPortfolioId = id;
          const actions = { scan: scanPortfolio, report: reportPortfolio, monitor: toggleMonitoring, delete: deletePortfolio };
          actions[button.dataset.action](id, button);
        });
      });
    });
  } catch (error) { setStatus(`Could not load portfolios: ${error.message}`, true); }
}

async function scanPortfolio(id) {
  try {
    setStatus("Scanning portfolio — scoring every asset…");
    const result = await api(`/api/portfolios/${id}/scan`, { method: "POST" });
    setStatus(`Scan complete: ${result.summary.asset_count} assets scored, ${result.alerts_raised} alert(s) raised.`);
    await loadSnapshot(id);
    await refreshPortfolios();
  } catch (error) { setStatus(`Scan failed: ${error.message}`, true); }
}

async function loadSnapshot(id) {
  try {
    const snapshot = await api(`/api/portfolios/${id}/snapshot`);
    renderSnapshot(snapshot);
  } catch (_) {
    $("pf-results").classList.add("hidden");
  }
}

function renderSnapshot(snapshot) {
  const summary = snapshot.summary || {};
  $("pf-results").classList.remove("hidden");
  $("pf-results-name").textContent = snapshot.portfolio_name || snapshot.portfolio_id;
  $("pf-scanned-at").textContent =
    `Scanned ${String(snapshot.scanned_at || "").replace("T", " ").slice(0, 16)} in "${snapshot.analysis_mode}" mode. ` +
    "Value at risk = insured value of assets rated high or severe. Expected annual loss appears when live/deep scans supply flood probabilities.";

  const weightedLevel = levelFromScore(Number(summary.value_weighted_risk_score) || 0);
  const verdictEl = $("pf-verdict");
  verdictEl.className = `verdict verdict-${weightedLevel}`;
  verdictEl.innerHTML = `<strong>${weightedLevel.toUpperCase()} portfolio.</strong> ${esc(VERDICTS[weightedLevel])} ` +
    `${money(summary.value_at_risk)} of ${money(summary.total_value)} sits in high or severe risk.`;

  const modeNote = $("pf-mode-note");
  if ((snapshot.analysis_mode || "demo") === "demo") {
    modeNote.classList.remove("hidden");
    modeNote.innerHTML = "This is a <strong>demo-mode</strong> scan: scores come from a repeatable, geography-aware model keyed to each location's real flood exposure (river deltas and low coasts read high; inland plateaus read low), so the workflow is fully testable offline. " +
      "For measured, per-site flood probabilities from actual satellite imagery, run a location in the <strong>Deep location analysis</strong> tab, or create a portfolio in <code>deep</code> mode.";
  } else {
    modeNote.classList.add("hidden");
  }

  renderAccumulation(summary.accumulation);

  const eal = summary.portfolio_expected_annual_loss || 0;
  $("pf-kpis").innerHTML = [
    kpi(money(summary.total_value), "Total insured value", null, "Sum of the value column across all assets in this portfolio."),
    kpi(money(summary.value_at_risk), `Value at high/severe risk (${pct(summary.value_at_risk_ratio)})`, LEVEL_COLORS.severe, "Combined value of every asset rated high or severe — the exposure you'd most want to act on."),
    kpi(String(summary.value_weighted_risk_score ?? "—"), "Value-weighted risk score (0–100)", null, "Average risk score across assets, weighted by value, so a risky high-value site moves it more than a risky cheap one."),
    kpi(eal ? money(eal) : "—", "Expected annual loss", null, "Sum of each asset's expected yearly flood loss. Populated by live/deep scans that measure real flood probability."),
  ].join("");

  const counts = summary.risk_level_counts || {};
  const values = summary.value_by_risk_level || {};
  const total = Math.max(1, summary.asset_count || 0);
  $("pf-distribution").innerHTML = LEVELS
    .filter((level) => counts[level])
    .map((level) => `<div class="dist-seg" style="width:${(counts[level] / total) * 100}%;background:${LEVEL_COLORS[level]}" title="${level}: ${counts[level]}"></div>`)
    .join("") || '<div class="hint">No assets scored.</div>';
  $("pf-dist-legend").innerHTML = LEVELS
    .map((level) => `<span><span class="dot" style="background:${LEVEL_COLORS[level]}"></span>${level}: ${counts[level] || 0} asset(s), ${money(values[level] || 0)}</span>`)
    .join("");

  const rows = (summary.top_risks || []).map((item) => {
    const full = (snapshot.assets || []).find((asset) => asset.asset_id === item.asset_id) || {};
    return `<tr>
      <td>${esc(item.asset_name)}<div class="hint">${esc(item.asset_id)}</div></td>
      <td>${esc(full.category || "—")}</td>
      <td>${esc(item.region || full.region || "—")}</td>
      <td class="num">${money(item.value)}</td>
      <td class="num">${item.risk_score}</td>
      <td>${levelBadge(item.risk_level)}</td>
      <td class="num">${full.annual_flood_probability != null ? pct(full.annual_flood_probability) : "—"}</td>
      <td class="num">${full.expected_annual_loss != null ? money(full.expected_annual_loss) : "—"}</td>
    </tr>`;
  }).join("");
  $("pf-top-table").querySelector("tbody").innerHTML =
    rows || '<tr><td colspan="8" class="hint">Run a scan to populate.</td></tr>';

  const failures = snapshot.failures || [];
  $("pf-failures").textContent = failures.length
    ? `${failures.length} asset(s) could not be analyzed: ${failures.map((f) => f.asset_id).join(", ")}`
    : "";

  renderPortfolioMap(snapshot);
}

function renderAccumulation(accumulation) {
  const card = $("pf-accumulation");
  if (!accumulation || !accumulation.available) { card.classList.add("hidden"); return; }
  card.classList.remove("hidden");

  const worst = accumulation.worst_cluster || {};
  $("pf-accum-kpis").innerHTML = [
    kpi(money(accumulation.single_event_pml), `Single-event PML (${pct(accumulation.single_event_pml_ratio)} of book)`, LEVEL_COLORS.severe,
      "Probable maximum loss if the single worst-exposed flood region floods all at once — the correlated exposure a per-asset view misses."),
    kpi(esc(worst.region || "—"), `Largest accumulation (${worst.asset_count || 0} asset${worst.asset_count === 1 ? "" : "s"}, ${pct(worst.value_share)} of value)`, null,
      "The flood region holding the most single-event loss. One event here drives the portfolio's worst day."),
    kpi(String(accumulation.cluster_count ?? "—"), "Flood regions the book spans", null,
      "Distinct flood clusters. More regions = more diversification of correlated flood risk."),
    kpi(accumulation.concentration_index != null ? accumulation.concentration_index.toFixed(2) : "—", "Concentration index (0–1)", null,
      "Herfindahl index of value by flood region. Near 0 = spread across many regions; near 1 = piled into one."),
  ].join("");

  const concLevel = accumulation.concentration_index >= 0.5 ? "severe" : accumulation.concentration_index >= 0.25 ? "high" : "low";
  const verdictEl = $("pf-accum-verdict");
  verdictEl.className = `verdict verdict-${concLevel}`;
  verdictEl.innerHTML = `<strong>${esc(accumulation.concentration_verdict)}.</strong> ${esc(accumulation.interpretation || "")}`;

  const rows = (accumulation.clusters || []).map((cluster) => `<tr>
    <td>${esc(cluster.region)}</td>
    <td class="num">${cluster.asset_count}</td>
    <td class="num">${money(cluster.value)}</td>
    <td class="num">${money(cluster.single_event_pml)}</td>
    <td>${levelBadge(cluster.max_risk_level)}</td>
  </tr>`).join("");
  $("pf-accum-table").querySelector("tbody").innerHTML = rows;
}

async function renderPortfolioMap(snapshot) {
  if (!window.L) { $("pf-map").innerHTML = '<p class="hint">Map needs internet access to load; the numbers above are unaffected.</p>'; return; }
  let scoreById = {};
  (snapshot.assets || []).forEach((asset) => { scoreById[asset.asset_id] = asset; });
  let detail;
  try { detail = await api(`/api/portfolios/${snapshot.portfolio_id}`); } catch (_) { return; }

  const map = makeMap("pf-map", [22, 79], 4);
  if (!map) return;
  const bounds = [];
  (detail.assets || []).forEach((asset) => {
    const center = centroidOfAoi(asset.aoi);
    if (!center) return;
    const scored = scoreById[asset.asset_id] || {};
    const level = scored.risk_level || "low";
    const color = LEVEL_COLORS[level] || "#5f6368";
    const marker = window.L.circleMarker(center, {
      radius: 9, color: "#fff", weight: 2, fillColor: color, fillOpacity: 0.9,
    }).addTo(map);
    marker.bindPopup(
      `<strong>${esc(asset.asset_name)}</strong><br />` +
      `Risk score: <strong>${scored.risk_score ?? "—"}</strong> (${String(level).toUpperCase()})<br />` +
      `Value: ${money(asset.value)}` +
      (scored.expected_annual_loss != null ? `<br />Expected annual loss: ${money(scored.expected_annual_loss)}` : "") +
      `<br /><span style="color:#5f6b76">${esc(VERDICTS[level] || "")}</span>`
    );
    bounds.push(center);
  });

  // Highlight the worst accumulation cluster — the region a single event hits hardest.
  const accumulation = (snapshot.summary || {}).accumulation;
  const worst = accumulation && accumulation.available ? worstClusterCentroid(accumulation) : null;
  if (worst) {
    window.L.circle([worst.latitude, worst.longitude], {
      radius: (accumulation.cluster_radius_km || 75) * 1000,
      color: LEVEL_COLORS.severe, weight: 2, dashArray: "6 5", fillColor: LEVEL_COLORS.severe, fillOpacity: 0.08,
    }).addTo(map).bindPopup(
      `<strong>Largest accumulation: ${esc(accumulation.worst_cluster.region)}</strong><br />` +
      `Single-event PML: ${money(accumulation.single_event_pml)}<br />` +
      `<span style="color:#5f6b76">If this region floods at once, this is the modelled loss.</span>`
    );
    bounds.push([worst.latitude, worst.longitude]);
  }
  if (bounds.length) map.fitBounds(bounds, { padding: [40, 40], maxZoom: 9 });
}

function worstClusterCentroid(accumulation) {
  const region = (accumulation.worst_cluster || {}).region;
  const match = (accumulation.clusters || []).find((cluster) => cluster.region === region);
  return match ? match.centroid : null;
}

async function reportPortfolio(id, button) {
  try {
    if (button) button.disabled = true;
    setStatus("Building portfolio report…");
    const result = await api(`/api/reports/portfolio/${id}`, { method: "POST", body: JSON.stringify({ format: "html" }) });
    openHtmlReport(result.html);
    setStatus("Report opened in a new tab (also saved server-side under exports/).");
  } catch (error) { setStatus(`Report failed: ${error.message}`, true); }
  finally { if (button) button.disabled = false; }
}

async function toggleMonitoring(id, button) {
  try {
    const enable = button.textContent.trim() === "Monitor";
    await api(`/api/portfolios/${id}/monitoring`, { method: "POST", body: JSON.stringify({ enabled: enable }) });
    setStatus(enable
      ? "Monitoring enabled — this portfolio will be re-scanned automatically and alerts raised on change."
      : "Monitoring stopped for this portfolio.");
    await refreshPortfolios();
  } catch (error) { setStatus(`Monitoring change failed: ${error.message}`, true); }
}

async function deletePortfolio(id) {
  if (!window.confirm("Delete this portfolio and its snapshots?")) return;
  try {
    await api(`/api/portfolios/${id}`, { method: "DELETE" });
    if (selectedPortfolioId === id) { selectedPortfolioId = null; $("pf-results").classList.add("hidden"); }
    setStatus("Portfolio deleted.");
    await refreshPortfolios();
  } catch (error) { setStatus(`Delete failed: ${error.message}`, true); }
}

/* ------------------------------------------------------------------ guided demo */

$("guided-demo").addEventListener("click", async () => {
  try {
    $("pf-csv").value = EXAMPLE_CSV;
    $("pf-name").value = "Example India Logistics";
    setStatus("Guided demo: creating an example portfolio of 5 real Indian locations…");
    const created = await api("/api/portfolios", {
      method: "POST",
      body: JSON.stringify({ name: `Example India Logistics ${new Date().toISOString().slice(11, 19)}`, csv: EXAMPLE_CSV }),
    });
    selectedPortfolioId = created.portfolio_id;
    setStatus("Guided demo: scanning all 5 assets…");
    await api(`/api/portfolios/${created.portfolio_id}/scan`, { method: "POST" });
    await refreshPortfolios();
    await loadSnapshot(created.portfolio_id);
    $("pf-results").scrollIntoView({ behavior: "smooth" });
    setStatus("Guided demo done: every asset scored, portfolio KPIs below. Next: press Monitor on the portfolio, or try the Deep location analysis tab.");
  } catch (error) { setStatus(`Demo failed: ${error.message}`, true); }
});

/* ------------------------------------------------------------------ deep tab */

let lastDeepAssetId = null;

function deepAoiRectangle() {
  const lat = Number($("dp-lat").value);
  const lon = Number($("dp-lon").value);
  const buffer = Number($("dp-buffer").value) || 1.0;
  if (!Number.isFinite(lat) || !Number.isFinite(lon)) return null;
  const latDelta = buffer / 111.32;
  const lonDelta = buffer / (111.32 * Math.max(0.1, Math.abs(Math.cos((lat * Math.PI) / 180))));
  return { lat, lon, bounds: [[lat - latDelta, lon - lonDelta], [lat + latDelta, lon + lonDelta]] };
}

function renderDeepMap() {
  const aoi = deepAoiRectangle();
  if (!aoi || !window.L) return;
  const map = makeMap("dp-map", [aoi.lat, aoi.lon], 12);
  if (!map) return;
  const marker = window.L.marker([aoi.lat, aoi.lon], { draggable: true }).addTo(map);
  const rect = window.L.rectangle(aoi.bounds, { color: "#1a73e8", weight: 2, fillOpacity: 0.08 }).addTo(map);
  map.fitBounds(aoi.bounds, { padding: [30, 30], maxZoom: 14 });
  marker.on("dragend", () => {
    const position = marker.getLatLng();
    $("dp-lat").value = position.lat.toFixed(4);
    $("dp-lon").value = position.lng.toFixed(4);
    renderDeepMap();
  });
}

["dp-lat", "dp-lon", "dp-buffer"].forEach((id) => $(id).addEventListener("change", renderDeepMap));

$("dp-run").addEventListener("click", async () => {
  const button = $("dp-run");
  const progress = $("dp-progress");
  const lat = Number($("dp-lat").value);
  const lon = Number($("dp-lon").value);
  if (!Number.isFinite(lat) || !Number.isFinite(lon)) {
    setStatus("Enter a valid latitude and longitude.", true);
    return;
  }
  const payload = {
    asset_id: `ui-${Date.now()}`,
    asset_name: $("dp-name").value.trim() || "Unnamed asset",
    aoi: aoiFromPoint(lat, lon, Number($("dp-buffer").value) || 1.0),
    event_date: $("dp-date").value || "2024-03-01",
    asset_value: Number($("dp-value").value) || 0,
    asset_category: $("dp-category").value,
    history_years: null,
    background: true,
  };
  button.disabled = true;
  $("dp-results").classList.add("hidden");
  const startedAt = Date.now();
  try {
    setStatus("Deep analysis submitted — fetching real satellite scenes.");
    const job = await api("/api/analyze/deep", { method: "POST", body: JSON.stringify(payload) });
    for (;;) {
      await new Promise((resolve) => setTimeout(resolve, 5000));
      const state = await api(`/api/jobs/${job.job_id}`);
      const elapsed = Math.round((Date.now() - startedAt) / 1000);
      progress.textContent = `status: ${state.status} · ${elapsed}s elapsed (typically 60–180s)`;
      if (state.status === "succeeded") { renderDeep(state.result); break; }
      if (state.status === "failed") throw new Error(state.error || "analysis failed");
    }
    setStatus("Deep analysis complete — real imagery and financials below.");
  } catch (error) {
    setStatus(`Deep analysis failed: ${error.message}`, true);
    progress.textContent = "";
  } finally { button.disabled = false; }
});

function renderDeep(analysis) {
  lastDeepAssetId = analysis.asset.asset_id;
  $("dp-results").classList.remove("hidden");
  $("dp-progress").textContent = "";

  const risk = analysis.risk || {};
  const color = LEVEL_COLORS[risk.level] || "#5f6368";
  $("dp-score").textContent = risk.score ?? "—";
  $("dp-level").textContent = String(risk.level || "").toUpperCase();
  $("dp-risk-banner").style.borderColor = color;
  $("dp-level").style.color = color;
  const floodProbability = (analysis.flood_frequency || {}).empirical_annual_flood_probability;
  $("dp-verdict").textContent = verdictText(risk.level, floodProbability);
  $("dp-reasons").innerHTML = (risk.main_reasons || []).map((reason) => `<div>• ${esc(reason)}</div>`).join("");

  $("dp-findings").innerHTML = (analysis.findings || []).map((finding, index) =>
    `<div class="finding"><strong>${index + 1}. ${esc(finding.title)}</strong><p>${esc(finding.detail)}</p></div>`).join("")
    || '<p class="hint">No findings returned.</p>';

  const imagery = analysis.imagery || {};
  const images = [
    ["before_image", "Before"],
    ["after_image", "After"],
    ["after_image_flood_overlay", "After — new water in red"],
    ["water_occurrence_heatmap", "Water occurrence — permanent (blue), flood-prone (yellow→red)"],
  ];
  const imageFigures = images
    .filter(([key]) => imagery[key])
    .map(([key, label]) => `<figure><img src="${imagery[key]}" alt="${esc(label)}" /><figcaption>${esc(label)}</figcaption></figure>`)
    .join("");
  const legendHtml = (imagery.legend || []).length
    ? `<div class="img-legend"><strong>What the markings mean</strong>` +
      imagery.legend.map((item) => `<div><span class="legend-key">${esc(item.marking)}</span> — ${esc(item.meaning)}</div>`).join("") +
      `</div>`
    : "";
  $("dp-images").innerHTML = imageFigures
    ? imageFigures + legendHtml
    : `<p class="hint">${esc(imagery.error || "No imagery returned.")}</p>`;

  const frequency = analysis.flood_frequency || {};
  const floodYears = frequency.flood_years || [];
  $("dp-history-kpis").innerHTML = frequency.observation_count ? [
    kpi(pct(frequency.empirical_annual_flood_probability), "Empirical annual flood probability"),
    kpi(String(floodYears.length), `Flood years observed${floodYears.length ? ` (${floodYears.join(", ")})` : ""}`),
    kpi(pct(frequency.land_flood_prone_fraction), "Of land observed flooded at least occasionally"),
    kpi(String(frequency.observation_count), `Real observations, ${(frequency.years_observed || []).length} years`),
  ].join("") : `<p class="hint">${esc(frequency.error || "No flood history available.")}</p>`;

  const terrain = analysis.terrain || {};
  $("dp-terrain-line").textContent = terrain.elevation_m
    ? `Terrain: ${terrain.elevation_m.min}–${terrain.elevation_m.max} m elevation, ${Math.round((terrain.near_sea_level_fraction || 0) * 100)}% within 2 m of sea level. ${terrain.drainage_assessment || ""}`
    : (terrain.error ? `Terrain unavailable: ${terrain.error}` : "");

  const financial = analysis.financial || {};
  $("dp-fin-kpis").innerHTML = financial.expected_annual_loss != null ? [
    kpi(money(financial.expected_annual_loss), `Expected annual loss (${pct(financial.loss_to_value_ratio, 2)} of value)`),
    kpi(money(financial.probable_maximum_loss), "Probable maximum loss (severe event)", LEVEL_COLORS.severe),
    kpi(money(financial.premium_indication_annual), "Indicative annual premium"),
    kpi(money(financial.ten_year_expected_loss), "10-year expected loss"),
  ].join("") : '<p class="hint">Set an asset value to get loss estimates.</p>';
}

$("dp-narrative").addEventListener("click", async () => {
  if (!lastDeepAssetId) return;
  const button = $("dp-narrative");
  try {
    button.disabled = true;
    setStatus("Writing the narrative report — this reads every number from the analysis…");
    const result = await api("/api/reports/narrative", { method: "POST", body: JSON.stringify({ asset_id: lastDeepAssetId }) });
    const html = `<!doctype html><meta charset="utf-8"><title>Narrative report</title>` +
      `<body style="max-width:760px;margin:40px auto;font-family:Georgia,serif;line-height:1.65;padding:0 20px">` +
      `<pre style="white-space:pre-wrap;font:inherit">${result.report_markdown.replace(/&/g, "&amp;").replace(/</g, "&lt;")}</pre></body>`;
    openHtmlReport(html);
    setStatus(`Narrative report ready: ${result.word_count} words, written by ${result.generator}. Also saved under exports/.`);
  } catch (error) { setStatus(`Narrative report failed: ${error.message}`, true); }
  finally { button.disabled = false; }
});

$("dp-report").addEventListener("click", async () => {
  if (!lastDeepAssetId) return;
  try {
    setStatus("Building full report…");
    const result = await api("/api/reports/asset", { method: "POST", body: JSON.stringify({ asset_id: lastDeepAssetId }) });
    openHtmlReport(result.html);
    setStatus("Full report opened in a new tab.");
  } catch (error) { setStatus(`Report failed: ${error.message}`, true); }
});

/* ------------------------------------------------------------------ alerts tab */

$("alerts-unack").addEventListener("change", refreshAlertsTab);

async function refreshAlertsTab() {
  try {
    const status = await api("/api/monitoring/status");
    $("mon-kpis").innerHTML = [
      kpi(status.running ? "ON" : "idle", "Background monitor", status.running ? LEVEL_COLORS.low : undefined),
      kpi(`${Math.round(status.interval_seconds / 3600)}h`, "Re-scan interval"),
      kpi(String((status.monitored_portfolios || []).length), "Portfolios monitored"),
      kpi(`±${status.score_delta_threshold}`, "Score change that triggers an alert"),
    ].join("");

    const unackOnly = $("alerts-unack").checked;
    const alerts = await api(`/api/alerts?unacknowledged_only=${unackOnly}&limit=50`);
    $("alerts-list").innerHTML = alerts.length ? alerts.map((alert) => `
      <div class="alert-item ${alert.acknowledged ? "acked" : ""}">
        <div>
          <div>${esc(alert.message)}</div>
          <div class="hint">${String(alert.created_at || "").replace("T", " ").slice(0, 16)} · ${esc(alert.portfolio_name)}</div>
        </div>
        ${alert.acknowledged ? '<span class="hint">acknowledged</span>' : `<button class="ghost" data-id="${alert.alert_id}" type="button">Acknowledge</button>`}
      </div>`).join("")
      : '<p class="hint">No alerts yet. Enable monitoring on a portfolio, then re-scan after conditions change.</p>';

    $("alerts-list").querySelectorAll("button[data-id]").forEach((button) => {
      button.addEventListener("click", async () => {
        await api(`/api/alerts/${button.dataset.id}/ack`, { method: "POST" });
        refreshAlertsTab();
      });
    });
  } catch (error) { setStatus(`Could not load monitoring status: ${error.message}`, true); }
}

/* ------------------------------------------------------------------ boot */

$("pf-csv").value = EXAMPLE_CSV;
checkConnection();
refreshPortfolios();
