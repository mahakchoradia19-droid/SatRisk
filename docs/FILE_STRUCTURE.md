# File Structure

This project is deliberately named in a simple way.

The goal is that someone should be able to open the repo and understand where things live without decoding fancy folder names.

## Main folders

- `app/`
  - This is the actual application.
  - It contains the API, pipeline, auth, dashboard, storage code, and satellite search code.

- `app/api/`
  - FastAPI routes live here.
  - This is where URLs like `/api/analyze` and `/api/satellite/search` are defined.

- `app/auth/`
  - API key checks live here.
  - For local work auth can be off.
  - For deployment, set `API_KEY` in the environment.

- `app/config/`
  - Environment settings live here.
  - This is where switches like `ENABLE_POSTGIS` and `ENABLE_QDRANT` are read.

- `app/export/`
  - Export code lives here.
  - GeoJSON export turns analysis results into clean map files.
  - GeoPackage export creates GIS-native `.gpkg` files when the geo stack is installed.
  - QGIS export creates a `.qgs` project file that points to the exported vectors.

- `app/jobs/`
  - Background jobs live here.
  - This lets the API accept a longer analysis request and return a job id immediately.

- `app/models/`
  - Request parsing and demo payload helpers live here.
  - I kept this simple so the core pipeline can run even without FastAPI installed.

- `app/pipeline/`
  - This is the main brain of the risk analysis.
  - It creates demo raster layers, detects water, built-up expansion, vegetation stress, and exposure zones.
  - It cleans masks, converts pixels to polygons, scores risk, and builds the decision report.
  - It also contains evaluation metrics and optional live satellite processing hooks.

- `app/rag/`
  - This is the explanation layer.
  - It uses a small local vector-search style retriever for the demo path.
  - In production mode, explanation chunks can also be saved into Qdrant.

- `app/qgis/`
  - QGIS checks live here.
  - It reports whether `qgis_process` and direct PyQGIS imports are available.

- `app/satellite/`
  - STAC satellite search code lives here.
  - This is how the project discovers real Sentinel and Landsat scenes.
  - Copernicus Data Space integration also lives here.

- `app/storage/`
  - Storage adapters live here.
  - `memory_store.py` is for local development.
  - `postgis_store.py` is for production geospatial storage.
  - `qdrant_store.py` is for vector DB evidence storage.

- `app/static/`
  - The browser dashboard lives here.
  - It is intentionally simple and product-like.

- `docs/`
  - Human explanation of the project.
  - Use this when presenting the project or preparing for interviews.

- `examples/`
  - Sample JSON requests.
  - Useful for Postman, curl, or Swagger.

- `scripts/`
  - Helper scripts.
  - `demo_server.py` runs without FastAPI so the project can be tried quickly.
  - `run_demo_analysis.py` prints a sample analysis JSON.
  - `check_production_stack.py` checks readiness, storage, and jobs for the Docker stack.

- `tests/`
  - Unit tests for the important pieces.
  - These use Python's built-in `unittest` so testing works without installing pytest.

## Why the structure is this way

- The API layer should not contain the flood logic.
- The pipeline should not care if the request came from FastAPI, a script, or a test.
- Satellite search should be separate from raster processing.
- Storage should be swappable.
- The RAG layer should explain the result, not secretly calculate the result.

That separation is what makes the project easier to debug and easier to explain in interviews.
