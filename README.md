# GeoRisk Copilot

This project is a satellite based risk-intelligence system for flood, built-up change, vegetation stress, and asset exposure.

In simple words:

- I give the system a location or a boundary on the map.
- It looks at satellite-like water, elevation, road, built-up, rainfall, and vegetation signals.
- It finds areas that look newly flooded, newly built-up, stressed, or exposed.
- It converts those risky pixels into map polygons.
- It gives a risk score for the asset.
- It explains the result in normal language so even a non-technical person can understand why the place is risky.

The first version still runs without any paid satellite account. That is intentional because the foundation should work cleanly first.

On top of that foundation, this repo now also has the serious version wired in: live Sentinel-1 / Sentinel-2 paths, Copernicus search routes, PostGIS storage, Qdrant evidence search, QGIS export, async jobs, and Docker Compose.

And on top of *that*, it is now a platform, not a one-shot tool:

- **Portfolio-scale analysis** — upload a CSV or GeoJSON of hundreds or thousands of assets and get batch risk analysis with portfolio-level aggregation: value at risk, value-weighted risk score, risk distribution, top risk assets.
- **Continuous monitoring** — enable monitoring on a portfolio and a background scheduler re-scans it, diffs risk against the previous snapshot, and raises alerts when an asset's risk level changes or its score jumps. Alerts can be pushed to a webhook (Slack, internal service).
- **Underwriter reports** — decision-grade HTML reports (zero extra dependencies) and PDF reports (with `reportlab`) for single assets and whole portfolios.
- **Multi-tenant API** — organizations with their own hashed API keys, plan tiers (starter / professional / enterprise), monthly call quotas, per-minute rate limits, and per-endpoint usage metering.
- **A self-explanatory dashboard** at `/` — the whole workflow on screen: paste a CSV of assets,
  scan, read KPIs (value at risk, expected annual loss), toggle monitoring, acknowledge alerts,
  run deep single-location analyses with live progress and real satellite images, and open
  underwriter reports — every step explained inline, plus a one-click 30-second guided demo.
- **Deep real-imagery analysis** (`POST /api/analyze/deep`) — no synthetic rasters: real Sentinel-2 pixels of the exact location. True-color before/after images with the detected flood overlay, cloud masking from the scene classification layer, per-scene adaptive Otsu water thresholds, NDVI/NDBI change detection, self-healing scene search that widens windows through cloudy periods, per-AOI cloud-quality grading, and a historical index timeline sampled from the full archive back to 2015 with trend and anomaly statistics. Reports embed the actual satellite images and the timeline chart.

## Why this is worth building

- Banks can use it before giving loans against properties.
- Insurance teams can use it before pricing flood risk.
- Logistics teams can use it to see if warehouses or roads are exposed.
- Climate and satellite companies can use the same idea for real-time monitoring.
- It shows backend APIs, geospatial thinking, raster processing, vector datasets, RAG, and product thinking in one clean project.

## What it does right now

1. Accepts an AOI, which means "area of interest", as a simple GeoJSON polygon.
2. Builds a deterministic demo raster for that area.
3. Detects old water, current water, newly flooded water, built-up expansion, vegetation stress, and exposure zones.
4. Cleans noisy raster pixels.
5. Converts risk pixels into vector map features.
6. Calculates a risk score from:
   - flood spread
   - newly flooded area
   - low elevation exposure
   - built-up exposure
   - road access exposure
   - built-up expansion
   - vegetation stress
   - overlapping exposure zones
7. Generates a plain-English explanation using a small local RAG-style evidence search.
8. Exports the risk vectors as GeoJSON.
9. Exports the same vectors as GeoPackage when the geo stack is installed.
10. Creates a QGIS project file that points to those vectors.
11. Builds a satellite scene plan for before/after Sentinel-1 and Sentinel-2 searches.
12. Calculates evaluation metrics like IoU, precision, recall, and F1 when reference masks are provided.
13. Returns a JSON response that can be shown in a dashboard or used by another service.
14. Runs long analyses as background jobs.
15. Saves analysis runs and vector geometries into PostGIS.
16. Saves explanation chunks into Qdrant so they can be searched later.
17. Checks QGIS, Copernicus, Planetary Computer, PostGIS, and Qdrant integration status.

## Project status

- The core multi-risk pipeline is working locally.
- The no-install demo server works with only Python and numpy.
- The FastAPI app is working with REST endpoints.
- STAC satellite search is included for open-data discovery.
- Live Sentinel-2 optical analysis is implemented.
- Live Sentinel-1 SAR analysis is implemented.
- Copernicus Data Space STAC, OData, token-check, and download routes are included.
- GeoJSON, GeoPackage, and QGIS export are included.
- Evaluation metrics are included.
- PostGIS storage is wired for analysis runs and geospatial risk vector geometries.
- Qdrant is wired for searchable explanation/evidence vectors.
- Docker Compose brings up the API, PostGIS, and Qdrant together.

## How to run the quick demo

Use this when you just want to see the system work without installing FastAPI.

```bash
make demo-server
```

Then open:

```text
http://127.0.0.1:8000
```

Click **Run Analysis**.

## How to run the real FastAPI app

Create a virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install the API dependencies:

```bash
pip install -r requirements.txt
```

Start the API:

```bash
make api
```

Open:

```text
http://127.0.0.1:8000
```

FastAPI docs will be available at:

```text
http://127.0.0.1:8000/docs
```

## How to run the production-shaped stack

Use this when you want the interview-grade version with the real backend services.

Create your local env file:

```bash
cp .env.example .env
```

Then start the services:

```bash
make prod-up
```

This starts:

- FastAPI on `http://127.0.0.1:8000`
- PostGIS on host port `55432`
- Qdrant on `http://127.0.0.1:6333`

PostGIS uses `55432` on your laptop because many machines already have local Postgres on `5432`. Inside Docker, the API still talks to `postgis:5432`.

Check the stack:

```bash
python3 scripts/check_production_stack.py
```

Run an async job:

```bash
curl -X POST http://127.0.0.1:8000/api/jobs/analyze \
  -H "Content-Type: application/json" \
  --data @examples/job_demo_analysis_request.json
```

## How to enable real satellite raster processing

The basic demo runs with light dependencies.

The live Sentinel-2 pipeline needs the geo stack:

```bash
pip install -r requirements-live.txt
```

Then use:

```http
POST /api/analyze/live
```

Important honesty:

- STAC scene search is already integrated.
- Live Sentinel-2 NDWI processing is implemented behind `/api/analyze/live`.
- Live Sentinel-1 SAR processing is implemented behind `/api/analyze/live-sar`.
- It needs `rasterio` to read real GeoTIFF/COG assets.
- Microsoft Planetary Computer assets may need URL signing, so `planetary-computer` is included in `requirements-live.txt`.
- Copernicus Data Space integration is available for STAC search, OData product search, token checks, and credential-based product downloads.
- PyQGIS is not a normal pip dependency. You need QGIS installed separately if you want direct `qgis.core` imports.

## Run tests

```bash
make test
```

The tests focus on the important foundation:

- AOI validation
- flood mask generation
- built-up expansion detection
- vegetation stress detection
- multi-layer vector export
- raster-to-vector conversion
- risk score behavior
- local RAG explanation
- STAC request body generation
- API key checking

## Example request

```json
{
  "asset_id": "warehouse-mumbai-demo",
  "asset_name": "Demo Warehouse",
  "aoi": {
    "type": "Polygon",
    "coordinates": [
      [
        [72.8200, 19.0200],
        [72.8500, 19.0200],
        [72.8500, 19.0500],
        [72.8200, 19.0500],
        [72.8200, 19.0200]
      ]
    ]
  },
  "analysis_mode": "demo",
  "parameters": {
    "water_threshold": 0.52,
    "built_up_threshold": 0.50,
    "vegetation_drop_threshold": 0.20,
    "minimum_flood_cells": 6,
    "minimum_change_cells": 8,
    "risk_sensitivity": "balanced"
  }
}
```

## Portfolio quickstart

Create an organization (admin key = `API_KEY` env var; open in local mode):

```bash
curl -X POST http://127.0.0.1:8000/api/admin/orgs \
  -H "Content-Type: application/json" \
  --data '{"name": "Acme Insurance", "plan": "professional"}'
```

The response contains the org's API key (shown only once). Then upload a portfolio:

```bash
curl -X POST http://127.0.0.1:8000/api/portfolios \
  -H "Content-Type: application/json" -H "X-API-Key: grk_..." \
  --data "{\"name\": \"India Logistics\", \"csv\": \"$(sed 's/$/\\n/' examples/portfolio_assets.csv | tr -d '\n')\"}"
```

Analyze it, enable monitoring, and pull a report:

```bash
curl -X POST http://127.0.0.1:8000/api/portfolios/<id>/analyze -H "X-API-Key: grk_..." -d '{}'
curl -X POST http://127.0.0.1:8000/api/portfolios/<id>/monitoring -H "X-API-Key: grk_..." -d '{"enabled": true}'
curl -X POST http://127.0.0.1:8000/api/reports/portfolio/<id> -H "X-API-Key: grk_..." -d '{"format": "html"}'
```

CSV columns: `asset_id, asset_name, latitude, longitude` (required), `buffer_km, value, category` (optional). `value` powers the value-at-risk numbers in portfolio summaries and reports.

Set `"analysis_mode": "deep"` (or `"live"` / `"sar"`) when creating a portfolio to scan it against
real Sentinel imagery instead of the demo rasters. Live batch scans skip per-asset images and
history to keep snapshots lean and are best run with `{"background": true}` — a deep analysis
takes tens of seconds per asset.

## Memory & capacity guardrails

Deep scans stream real satellite data, and the server is designed so that no
combination of requests can OOM it:

- **Windowed, decimated raster reads** — every band is read as a windowed COG
  request decimated to at most `RASTER_WINDOW_MAX_SIZE`² pixels (client-supplied
  sizes are clamped). A full deep scan's working arrays stay in the tens of MB.
- **Bounded GDAL cache** — GDAL's block cache defaults to 5% of system RAM; the
  app caps it at `GDAL_CACHE_MAX_MB` (128 MB) before the first raster open.
- **A global scan gate** — at most `MAX_CONCURRENT_HEAVY_SCANS` raster scans run
  at once across *all* entry points (inline API calls, background jobs,
  portfolio batches, the monitoring scheduler). Inline callers that can't get a
  slot within `INLINE_SCAN_WAIT_SECONDS` receive HTTP 429 with guidance to
  resubmit as `{"background": true}`.
- **Job queue backpressure & retention** — submits beyond `MAX_QUEUED_JOBS` are
  rejected with 429 instead of piling up, and only the newest
  `MAX_RETAINED_JOB_RESULTS` completed results (which embed satellite images)
  are kept in memory; older ones are evicted, oldest records dropped.
- **Optional external workers (Celery)** — set `CELERY_BROKER_URL` (e.g. Redis)
  and run `celery -A app.jobs.celery_worker worker --concurrency=2`: registered
  job types (`analysis:deep`, `portfolio:analyze`) then execute in separate
  worker processes and never touch the API process's memory. Without a broker,
  everything falls back to the built-in bounded thread executor, so the
  no-install demo still works.

Live capacity is visible at `GET /api/monitoring/status` under `capacity`
(active scans, queue depth, backend in use).

## Main API endpoints

- `GET /health`
- `GET /ready`
- `GET /api/demo-request`
- `GET /api/live/requirements`
- `GET /api/integrations/status`
- `GET /api/storage/status`
- `GET /api/copernicus/status`
- `POST /api/analyze`
- `POST /api/analyze/live`
- `POST /api/analyze/live-sar`
- `POST /api/storage/migrate`
- `POST /api/jobs/analyze`
- `GET /api/jobs`
- `GET /api/jobs/{job_id}`
- `GET /api/analysis-runs`
- `GET /api/analysis-runs/{analysis_id}`
- `POST /api/evidence/search`
- `POST /api/copernicus/token-check`
- `POST /api/copernicus/stac/search`
- `POST /api/copernicus/products/search`
- `POST /api/copernicus/products/download`
- `POST /api/export/geojson`
- `POST /api/export/geopackage`
- `POST /api/export/qgis`
- `POST /api/evaluate`
- `POST /api/satellite/plan`
- `POST /api/satellite/search`

Platform endpoints (portfolio, monitoring, reports, tenants):

- `POST /api/analyze/deep` (real imagery + history; add `{"background": true}` to run as a job)

- `POST /api/portfolios` (create from `csv` or `geojson`)
- `GET /api/portfolios`
- `GET /api/portfolios/{id}`
- `DELETE /api/portfolios/{id}`
- `POST /api/portfolios/{id}/analyze` (inline, or `{"background": true}` for a job)
- `GET /api/portfolios/{id}/snapshot`
- `GET /api/portfolios/{id}/history`
- `POST /api/portfolios/{id}/monitoring`
- `POST /api/portfolios/{id}/scan`
- `GET /api/monitoring/status`
- `GET /api/alerts`
- `POST /api/alerts/{id}/ack`
- `POST /api/reports/asset` (`format`: `html` or `pdf`)
- `POST /api/reports/portfolio/{id}`
- `GET /api/reports/support`
- `GET /api/plans`
- `GET /api/usage`
- `POST /api/admin/orgs`, `GET /api/admin/orgs`, `POST /api/admin/orgs/{id}/rotate-key`, `POST /api/admin/orgs/{id}/plan`, `DELETE /api/admin/orgs/{id}`, `GET /api/admin/orgs/{id}/usage`

## File structure

```text
app/
  api/          FastAPI routes
  auth/         API key checks
  config/       environment settings
  export/       GeoJSON, GeoPackage, and QGIS export helpers
  jobs/         background job manager
  models/       request and response helpers
  monitoring/   scheduled portfolio re-scans and change alerts
  pipeline/     flood detection and risk scoring
  portfolio/    bulk asset ingestion, batch analysis, risk aggregation
  qgis/         QGIS and qgis_process checks
  rag/          local explanation and vector-search fallback
  reports/      underwriter-grade HTML and PDF risk reports
  satellite/    STAC, Planetary Computer, and Copernicus clients
  static/       browser dashboard
  storage/      memory, PostGIS, and Qdrant storage layers
  tenants/      organizations, API keys, plans, usage metering
  utils/        small geo/json helpers
docs/           beginner-friendly project notes
examples/       sample requests
scripts/        local demo and CLI helpers
tests/          unittest tests
```

More detail is in `docs/FILE_STRUCTURE.md`.

Useful docs:

- `docs/API_GUIDE.md`
- `docs/ARCHITECTURE.md`
- `docs/DATA_SOURCES.md`
- `docs/DEMO_SCRIPT.md`
- `docs/INTERVIEW_STORY.md`
- `docs/PRODUCTION_STACK.md`
- `docs/ROADMAP.md`

## Open-data plan

The app is designed around STAC, which is a common API style for searching satellite imagery by place and time.

The intended live sources are:

- Sentinel-1 SAR for flood detection when clouds are present.
- Sentinel-2 optical imagery for water, vegetation, and built-up signals.
- SRTM or similar elevation data for low-lying area checks.
- Rainfall products later, so we can connect flood risk to recent storms.

## What makes this interview-grade

- It is not just a notebook.
- It has an API.
- It has auth.
- It has a UI.
- It has tests.
- It has a readable folder structure.
- It has a real product story.
- It separates demo analysis from live satellite search.
- It converts multiple raster-derived signals into vector datasets.
- It already writes to PostGIS and Qdrant in production mode instead of hardcoding everything into one file.

## Next upgrades

1. Add a small manually labeled evaluation dataset.
2. Add richer map styling for the QGIS project.
3. Add address geocoding so users can submit an address as well as an AOI.
4. Add rainfall and DEM ingestion as live data layers.
5. Add a worker queue for heavier live imagery jobs.
6. Deploy the API and dashboard.

## What changed in the stronger version

- The project now has a live-satellite path instead of only a demo path.
- The API can plan before/after Sentinel searches around an event date.
- The code can build NDWI from real green and NIR assets when `rasterio` is installed.
- The code can process real Sentinel-1 RTC `VV`/`VH` assets for cloud-tolerant flood detection.
- `/api/integrations/status` tells you whether PyQGIS and Planetary Computer URL signing are actually available.
- Copernicus Data Space STAC and OData routes are now backend-connected.
- The dashboard can export GeoJSON, GeoPackage, and QGIS files.
- The demo now returns flood, water extent, built-up expansion, vegetation stress, and exposure-zone vectors.
- The response includes a business-facing decision recommendation.
- The platform can report IoU, precision, recall, and F1 for validation.
- The project is still runnable without paid accounts, which keeps demos smooth.
