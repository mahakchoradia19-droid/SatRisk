# SatRisk

**Satellite flood-risk intelligence for the people who carry the risk.**

Before a bank lends against a warehouse, an insurer prices a policy, or a
logistics company signs a ten-year lease, one question matters more than any
map: *does this specific piece of ground actually flood?* SatRisk
answers it empirically — by looking at a decade of real satellite observations
of the exact site — and translates what it sees into risk scores, expected
losses, and written reports a committee can act on.

In one sentence: give it a location (or a thousand), and it tells you how often
that land has actually been under water, what that history costs per year in
money, and it keeps watching so you find out when the answer changes.

---

## Why this exists

Flood-zone maps are coarse, often stale, and silent about the one property you
care about. Site surveys are accurate but cost hundreds per visit and describe
a single day. Between those two options sits a decade of free, public,
sub-20-metre satellite imagery that has photographed every site on Earth
every few days since 2015 — and almost nobody underwriting property risk
looks at it.

SatRisk closes that gap:

- **Banks** can check collateral before lending against it.
- **Insurers** can price flood cover from observed frequency, not zone averages.
- **Logistics and real-estate teams** can compare candidate sites on evidence.
- **Anyone holding a portfolio** can find out which 5% of their assets carry
  80% of their flood exposure — and get an alert when a site's behaviour changes.

## What it does

### Portfolio-scale analysis
Upload a CSV or GeoJSON of hundreds or thousands of assets and get batch risk
analysis with portfolio-level aggregation: total value at risk, value-weighted
risk score, risk distribution, and the top-risk assets ranked. One failed asset
never sinks the batch — failures are collected and reported alongside results.

### Accumulation intelligence — the exposure that hits all at once
Per-asset scores answer "does this site flood?" An insurer with a book of
assets needs the next question: *how much of my value floods at the same time?*
A single monsoon or cyclone floods a whole region together, so geographically
clustered assets are correlated risk. Every portfolio scan now computes:

- **Flood-region clusters** — assets grouped by proximity (a single event's
  footprint), each labelled with its region.
- **Single-event PML** — the modelled loss if the single worst-exposed cluster
  floods together, weighted by each asset's risk level. This is the number a
  reinsurance or accumulation desk underwrites against, and it is invisible to
  per-asset scoring.
- **Concentration index** — a Herfindahl index of value by flood region, so a
  book piled into one delta reads differently from one spread across the country.

The dashboard surfaces this as an intelligence card and draws the worst
accumulation cluster on the map.

### Geography-aware demo mode
The no-credential demo is keyed to real flood geography: a deterministic,
offline susceptibility prior built from India's documented flood zones
(Brahmaputra and Ganges systems, the Bihar plains, the Mumbai/Chennai/Kerala
/Odisha coasts) plus a global tropical/coastal fallback. A delta warehouse
reads high, an inland plateau site reads low — so the demo tells a true story
and the map lights up green→red instead of a uniform wall. The live and deep
pipelines still derive risk from real imagery; the prior only shapes the
offline demo and names regions.

### Deep single-site analysis — real pixels, not proxies
`POST /api/analyze/deep` works entirely from real Sentinel-2 imagery of the
exact location:

- **Empirical flood history.** The archive is sampled back to 2015 and every
  pixel is classified by how often it has been observed wet: permanent water
  (the sea being the sea), seasonal water, occasionally flooded land, dry land.
  The output is an *observed* annual flood probability — how many of the last
  ten years this land actually flooded — not a modelled guess. Tides and
  riverbanks are excluded by construction, so a coastal site is not "flooded"
  simply because the ocean is next to it.
- **True-colour evidence.** Real before/after satellite photographs, the
  detected flood overlay, and a water-occurrence heatmap, embedded in reports.
- **Adaptive detection.** Cloud masking from the scene-classification layer,
  per-scene Otsu water thresholds (clamped to physically plausible ranges),
  NDVI/NDBI change detection, and a self-healing scene search that widens its
  window through cloudy monsoon periods.
- **Terrain.** Copernicus GLO-30 elevation: how much of the site sits within
  two metres of sea level, where water pools, whether it can drain.
- **History-aware scoring.** A quiet before/after pair can never score "low"
  for a site the archive has watched flood nine years running — the multi-year
  record floors the event score.

### Financial translation
Physical findings become money: expected annual loss, probable maximum loss,
an indicative annual premium, and ten-year expected loss — computed from the
observed flood probability, terrain-adjusted damage ratios, and asset value,
with every assumption listed for audit. The difference between "risk score 71"
and "this costs ₹239,000 a year" is the difference between a curiosity and a
decision.

### Continuous monitoring
Enable monitoring on a portfolio and a background scheduler re-scans it,
diffs each result against the previous snapshot, and raises alerts when an
asset's risk level changes or its score moves materially. Alerts can be pushed
to any webhook (Slack, an internal service).

### Reports people actually read
- **Underwriter reports** — decision-grade HTML (zero extra dependencies) and
  PDF (with `reportlab`), embedding the actual satellite images, the historical
  timeline, and the reasoning.
- **Narrative reports** — a written assessment structured for an underwriting
  committee: executive summary, evidence, terrain, financial interpretation,
  limitations, recommendation. With no API key a built-in composer writes it
  offline and you get roughly 900 words. With a **Gemini API key** configured
  the wording is done by Gemini under strict instructions to use only the
  analysis facts, and the reports run longer — the prompt asks for 1,800–3,000
  words and the result is accepted only if it clears 600. Either way every
  number traces back to the pipeline; the model words the report, it does not
  make the risk calls.

### A dashboard that explains itself
The web UI at `/` walks through the whole workflow: paste assets, scan, see
the portfolio on an interactive map with risk-coloured pins, read
plain-language verdicts ("send for manual review before you lend") rather than
bare scores, run deep analyses with live progress and real imagery, toggle
monitoring, acknowledge alerts, and open reports — with a one-click 30-second
guided demo for first-time visitors.

### Multi-tenant API
Organizations with individually hashed API keys, plan tiers (starter /
professional / enterprise), monthly call quotas, per-minute rate limits, and
per-endpoint usage metering. Admin endpoints create orgs, rotate keys, and
inspect usage.

---

## Quick start

### The 30-second version (no installation beyond Python + numpy)

```bash
make demo-server
```

Open `http://127.0.0.1:8000` and press **Run the 30-second demo**.

### The full API

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
make api
```

Open `http://127.0.0.1:8000` — interactive API docs live at `/docs`.

### Real satellite processing

The live Sentinel-2/Sentinel-1 pipelines need the geo stack:

```bash
pip install -r requirements-live.txt
```

Then use `POST /api/analyze/deep` (or `/api/analyze/live`,
`/api/analyze/live-sar`). No paid accounts are required — imagery comes from
open STAC catalogues (Microsoft Planetary Computer, Copernicus Data Space).

### Beautifully worded reports with a free Gemini key

```bash
export GEMINI_API_KEY=your_free_key   # aistudio.google.com — free tier is enough
```

Then `POST /api/reports/narrative {"asset_id": "..."}` (or press **Write
2,000-word narrative report** in the dashboard after a deep analysis). Without
a key, the offline composer produces the same report structure — the system
never *requires* an LLM.

### The production-shaped stack

```bash
cp .env.example .env
make prod-up          # FastAPI + PostGIS (host port 55432) + Qdrant, via Docker Compose
python3 scripts/check_production_stack.py
```

---

## Memory & capacity guardrails

Deep scans stream real satellite data, so the raster path — which is where the
memory actually goes — is bounded at every step:

- **Windowed, decimated raster reads** — every band is fetched as a windowed
  COG request decimated to at most `RASTER_WINDOW_MAX_SIZE`² pixels
  (client-supplied sizes are clamped). A full deep scan's working arrays stay
  in the tens of megabytes.
- **Bounded GDAL cache** — GDAL's block cache defaults to 5% of system RAM;
  the app caps it at `GDAL_CACHE_MAX_MB` (128 MB) before the first raster open.
- **A global scan gate** — at most `MAX_CONCURRENT_HEAVY_SCANS` raster scans
  run at once across *all* entry points: inline API calls, background jobs,
  portfolio batches, and the monitoring scheduler share one budget. Inline
  callers that can't get a slot within `INLINE_SCAN_WAIT_SECONDS` receive
  HTTP 429 with guidance to resubmit as `{"background": true}`.
- **Job-queue backpressure and retention** — submits beyond `MAX_QUEUED_JOBS`
  are rejected with 429 instead of piling up, and only the newest
  `MAX_RETAINED_JOB_RESULTS` completed results (which embed satellite images)
  stay in memory; older payloads are evicted, the oldest records dropped.
- **Optional external workers (Celery)** — set `CELERY_BROKER_URL` (e.g.
  Redis) and run `celery -A app.jobs.celery_worker worker --concurrency=2`:
  registered job types (`analysis:deep`, `portfolio:analyze`) then execute in
  separate worker processes and never touch the API process's memory. Without
  a broker everything falls back to the built-in bounded thread executor, so
  the no-install demo is unchanged.

Live capacity — active scans, queue depth, backend in use — is visible at
`GET /api/monitoring/status` under `capacity`.

What is *not* bounded: completed analyses are kept in an in-process dict that
has no size limit, and each one holds base64 PNGs of the imagery. Job results
are capped, these are not. A long-running single process that serves enough
distinct analyses will grow until it is restarted. Moving that store to Redis
or disk is the next thing on the list.

---

## Portfolio quickstart

Create an organization (admin key = `API_KEY` env var; open in local mode):

```bash
curl -X POST http://127.0.0.1:8000/api/admin/orgs \
  -H "Content-Type: application/json" \
  --data '{"name": "Acme Insurance", "plan": "professional"}'
```

The response contains the org's API key (shown only once). Upload a portfolio:

```bash
curl -X POST http://127.0.0.1:8000/api/portfolios \
  -H "Content-Type: application/json" -H "X-API-Key: grk_..." \
  --data "{\"name\": \"India Logistics\", \"csv\": \"$(sed 's/$/\\n/' examples/portfolio_assets.csv | tr -d '\n')\"}"
```

Analyze it, enable monitoring, pull a report:

```bash
curl -X POST http://127.0.0.1:8000/api/portfolios/<id>/analyze -H "X-API-Key: grk_..." -d '{}'
curl -X POST http://127.0.0.1:8000/api/portfolios/<id>/monitoring -H "X-API-Key: grk_..." -d '{"enabled": true}'
curl -X POST http://127.0.0.1:8000/api/reports/portfolio/<id> -H "X-API-Key: grk_..." -d '{"format": "html"}'
```

CSV columns: `asset_id, asset_name, latitude, longitude` (required);
`buffer_km, value, category` (optional — `value` powers every money figure).
Set `"analysis_mode": "deep"` (or `"live"` / `"sar"`) when creating a portfolio
to scan against real Sentinel imagery; batch deep scans are best run with
`{"background": true}`.

## Example single-asset request

```json
{
  "asset_id": "warehouse-mumbai-demo",
  "asset_name": "Demo Warehouse",
  "aoi": {
    "type": "Polygon",
    "coordinates": [[
      [72.8200, 19.0200], [72.8500, 19.0200], [72.8500, 19.0500],
      [72.8200, 19.0500], [72.8200, 19.0200]
    ]]
  },
  "analysis_mode": "demo"
}
```

---

## API surface

Core analysis and data:

- `GET /health` · `GET /ready` · `GET /api/demo-request` · `GET /api/live/requirements`
- `POST /api/analyze` (demo) · `POST /api/analyze/live` (Sentinel-2) ·
  `POST /api/analyze/live-sar` (Sentinel-1) ·
  `POST /api/analyze/deep` (full real-imagery + history; supports `{"background": true}`)
- `POST /api/jobs/analyze` · `GET /api/jobs` · `GET /api/jobs/{job_id}`
- `GET /api/analysis-runs` · `GET /api/analysis-runs/{analysis_id}` · `POST /api/evidence/search`
- `POST /api/export/geojson` · `POST /api/export/geopackage` · `POST /api/export/qgis`
- `POST /api/evaluate` (IoU / precision / recall / F1 against reference masks)
- `POST /api/satellite/plan` · `POST /api/satellite/search`
- Copernicus Data Space: `GET /api/copernicus/status` · `POST /api/copernicus/token-check` ·
  `POST /api/copernicus/stac/search` · `POST /api/copernicus/products/search` ·
  `POST /api/copernicus/products/download`
- Storage: `GET /api/storage/status` · `POST /api/storage/migrate` · `GET /api/integrations/status`

Platform (portfolios, monitoring, reports, tenants):

- `POST /api/portfolios` (from `csv` or `geojson`) · `GET /api/portfolios` ·
  `GET /api/portfolios/{id}` · `DELETE /api/portfolios/{id}`
- `POST /api/portfolios/{id}/analyze` · `GET /api/portfolios/{id}/snapshot` ·
  `GET /api/portfolios/{id}/history` · `POST /api/portfolios/{id}/scan` ·
  `POST /api/portfolios/{id}/monitoring`
- `GET /api/monitoring/status` (includes live `capacity`) · `GET /api/alerts` ·
  `POST /api/alerts/{id}/ack`
- `POST /api/reports/asset` (`format`: `html` | `pdf`) ·
  `POST /api/reports/portfolio/{id}` ·
  `POST /api/reports/narrative` (written report; ~900 words offline, longer with Gemini) ·
  `GET /api/reports/support`
- `GET /api/plans` · `GET /api/usage`
- Admin: `POST /api/admin/orgs` · `GET /api/admin/orgs` ·
  `POST /api/admin/orgs/{id}/rotate-key` · `POST /api/admin/orgs/{id}/plan` ·
  `DELETE /api/admin/orgs/{id}` · `GET /api/admin/orgs/{id}/usage`

---

## How the analysis actually works

1. **Scene selection.** STAC search finds candidate Sentinel-2 scenes around
   the event date; candidates are ranked by *actual cloudiness over the AOI*,
   not scene-level metadata, and the search self-heals through cloudy periods
   by widening its window (45 → 75 → 120 days) and relaxing cloud limits.
2. **Index computation.** Green/red/NIR/SWIR bands are read as windowed,
   decimated COG requests; clouds are masked with the scene-classification
   layer; NDWI (water), NDVI (vegetation), NDBI (built-up) are computed.
3. **Water detection.** Per-scene adaptive Otsu thresholds on NDWI, clamped to
   a physically plausible range so a dry scene cannot hallucinate water.
4. **History.** The archive back to 2015 is sampled at regular intervals; each
   pixel is classified by wet-occurrence into permanent / seasonal /
   occasional / dry. Permanent water is excluded from flood detection — the
   tide moving the waterline is not a flood.
5. **Scoring.** Event-window changes are scored, then floored by the
   empirical history so the multi-year record always wins over a lucky pair
   of quiet photographs.
6. **Money.** Observed probability × terrain-and-category-adjusted damage
   ratio × asset value, capped and fully audited.
7. **Words.** Findings become plain-English narrative — template-driven in
   the pipeline, and optionally long-form prose via Gemini for committee-ready
   reports.

## Project structure

```text
app/
  analytics/    terrain, empirical flood frequency, financial loss modelling
  api/          FastAPI routes (core + platform)
  auth/         API key checks
  config/       environment settings
  export/       GeoJSON, GeoPackage, and QGIS export
  imagery/      indices, true-colour rendering, archive time series
  jobs/         background jobs: bounded executor, registry, optional Celery
  models/       request/response helpers
  monitoring/   scheduled portfolio re-scans and change alerts
  pipeline/     flood detection, risk scoring, deep analysis, scan gate
  portfolio/    bulk ingestion, batch analysis, aggregation
  qgis/         QGIS integration checks
  rag/          local explanation and evidence search
  reports/      HTML, PDF, and long-form narrative reports
  satellite/    STAC, Planetary Computer, and Copernicus clients
  static/       the browser dashboard
  storage/      memory, PostGIS, and Qdrant storage layers
  tenants/      organizations, API keys, plans, usage metering
  utils/        small geo/JSON helpers
docs/           project notes (architecture, API guide, data sources, roadmap)
examples/       sample requests and portfolio CSVs
scripts/        demo server and stack checks
tests/          unit tests (140, all offline — no network required)
```

More detail: `docs/FILE_STRUCTURE.md`, `docs/ARCHITECTURE.md`,
`docs/API_GUIDE.md`, `docs/DATA_SOURCES.md`, `docs/PRODUCTION_STACK.md`,
`docs/ROADMAP.md`.

## Tests

```bash
make test
```

The suite covers AOI validation, flood-mask generation, change detection,
raster-to-vector conversion, risk-score behaviour, empirical frequency
classification, terrain assessment, the financial model, history-aware score
blending, narrative generation (prompt discipline and the offline composer),
job retention and backpressure, scan-gate concurrency, portfolio batching,
monitoring alerts, multi-tenancy, and report building — all without network
access.

## Data sources & honesty

- **Sentinel-2** optical imagery (2015→) for water, vegetation, and built-up
  signals; **Sentinel-1** SAR for cloud-tolerant flood detection.
- **Copernicus GLO-30** elevation for terrain and drainage.
- All open data via STAC — the system runs end-to-end without paid accounts.

And the honest edges, stated rather than hidden: optical satellites cannot see
through cloud, so monsoon weeks are undersampled and observed flood
frequencies skew conservative; a decade is a good record but not a long one
for tail events; and the financial model is an indicative screening tool, not
a hydraulic study — which is why every report lists its assumptions for audit.

## Configuration

Copy `.env.example` and adjust. The interesting groups:

| Group | Variables |
|---|---|
| Auth & tenancy | `API_KEY` (admin), per-org keys via `/api/admin/orgs` |
| Capacity | `MAX_CONCURRENT_HEAVY_SCANS`, `MAX_QUEUED_JOBS`, `MAX_RETAINED_JOB_RESULTS`, `INLINE_SCAN_WAIT_SECONDS`, `RASTER_WINDOW_MAX_SIZE`, `GDAL_CACHE_MAX_MB` |
| Workers | `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND` |
| Narrative reports | `GEMINI_API_KEY` (free tier works), `GEMINI_MODEL` |
| Monitoring | `MONITOR_INTERVAL_SECONDS`, `MONITOR_SCORE_DELTA`, `ALERT_WEBHOOK_URL` |
| Storage | `ENABLE_POSTGIS`, `POSTGIS_DSN`, `ENABLE_QDRANT`, `QDRANT_URL` |
| Imagery | `DEFAULT_STAC_ENDPOINT`, Copernicus credentials |

## Roadmap

1. A small manually labelled evaluation dataset for detection accuracy.
2. Address geocoding, so a street address is as good as a polygon.
3. Rainfall ingestion, connecting observed floods to the storms that caused them.
4. Richer QGIS project styling.
5. Hosted deployment of the API and dashboard.

## How this was built

Written with heavy AI assistance. The commit history says so plainly and I would
rather state it here than have you find it there.

What I want to be judged on is the part the assistance does not do for you.
Three decisions I made and can defend:

**One scan gate, not one per caller** — `app/pipeline/scan_gate.py`. Four
separate entry points can start a raster scan (inline API calls, background
jobs, portfolio batches, the monitoring scheduler) and each is happy to
allocate hundreds of megabytes. They share a single global semaphore instead of
each holding its own limit, because per-caller limits multiply and the memory
ceiling is a property of the process, not of whoever asked. The test runs six
threads and asserts peak concurrency never goes above two.

**Subtracting permanent water** — `app/pipeline/deep_analysis.py`. Naive NDWI
differencing calls a river a flood every time its level moves. The deep pipeline
builds a permanent-water mask from the historical stack and subtracts it, so
"new water" means water that is not normally there.

**Scoring only what was measured** — `app/pipeline/risk.py`. The live endpoints
produce two of the model's eight signals, and the scorer used to count the other
six as zero. That capped those endpoints at 42/100 against a "high" threshold of
60 — the flagship endpoint of a flood-risk tool could not report a flood, and
the one test covering the scorer passed a hand-written metric dict that no
pipeline actually emits, which is why it went unnoticed. It now renormalises
over the metrics a pipeline really supplied and returns `coverage` so the caller
knows how much of the model stood behind the number. `tests/test_risk.py` pins
each pipeline's real metric schema and asserts every one of them can reach
"severe".
