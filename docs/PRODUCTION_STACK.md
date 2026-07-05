# Production Stack

This is the production-shaped version of the project.

It is not just a notebook and not just a local demo.

## Services

- `api`
  - FastAPI application.
  - Runs analysis endpoints, live satellite endpoints, exports, jobs, and health checks.

- `postgis`
  - Stores analysis runs.
  - Stores flood, built-up, vegetation, and exposure vector geometries.
  - Uses the schema in `app/storage/schema.sql`.

- `qdrant`
  - Stores explanation/evidence vectors.
  - Used by `/api/evidence/search`.

## Important endpoints

- `GET /health`
- `GET /ready`
- `GET /api/storage/status`
- `POST /api/storage/migrate`
- `POST /api/jobs/analyze`
- `GET /api/jobs`
- `GET /api/jobs/{job_id}`
- `GET /api/analysis-runs`
- `GET /api/analysis-runs/{analysis_id}`
- `POST /api/evidence/search`
- `POST /api/export/geojson`
- `POST /api/export/geopackage`
- `POST /api/export/qgis`

## Run production stack locally

Create a real `.env` file first:

```bash
cp .env.example .env
```

Set at least:

```text
API_KEY=change-this-before-deploying
ENABLE_POSTGIS=true
ENABLE_QDRANT=true
POSTGRES_PASSWORD=change-this-too
```

For local development, PostGIS is published on host port `55432` because many laptops
already have Postgres on `5432`. Inside Docker, the API still talks to
`postgis:5432`.

Then run:

```bash
make prod-up
```

Open:

```text
http://127.0.0.1:8000
```

Check readiness:

```bash
python3 scripts/check_production_stack.py
```

## Run an async analysis job

```bash
curl -X POST http://127.0.0.1:8000/api/jobs/analyze \
  -H "Content-Type: application/json" \
  -H "X-API-Key: change-this-before-deploying" \
  --data @examples/job_demo_analysis_request.json
```

Then check:

```bash
curl http://127.0.0.1:8000/api/jobs/{job_id}
```

## Job types

- `demo`
- `sentinel2`
- `sentinel1`

Use `sentinel1` for the SAR flood path because it works better when optical imagery is cloudy.

## What is production-ready here

- Dockerized API.
- PostGIS service.
- Qdrant service.
- Health and readiness endpoints.
- Async job API for long analysis.
- Persistent analysis runs.
- Persistent risk vector geometries.
- Persistent evidence chunks.
- GeoJSON, GeoPackage, and QGIS export.
- QGIS app and `qgis_process` detection.
- Copernicus STAC/OData backend routes.
- Live Sentinel-1 and Sentinel-2 paths.

## What still needs real deployment work

- Real secrets management.
- HTTPS and domain routing.
- CI/CD.
- Cloud object storage for large downloaded products.
- A proper task queue like Celery/RQ if job volume grows.
- Labelled evaluation data and model calibration.
