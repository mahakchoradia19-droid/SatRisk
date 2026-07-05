# Architecture

This is the current system shape.

```mermaid
flowchart TD
    A["User AOI or asset boundary"] --> B["API layer"]
    B --> C["Demo raster provider"]
    B --> D["STAC satellite search"]
    B --> N["Copernicus OData"]
    D --> E["Live raster hooks"]
    C --> F["Multi-risk raster pipeline"]
    E --> F
    F --> G["Raster mask cleaning"]
    G --> H["Raster to vector conversion"]
    H --> I["Risk scoring"]
    I --> P["Decision report"]
    I --> J["Plain-English explanation"]
    H --> K["GeoJSON export"]
    H --> Q["GeoPackage export"]
    H --> L["QGIS project export"]
    H --> R["PostGIS vector storage"]
    J --> S["Qdrant evidence storage"]
    I --> M["Dashboard"]
    P --> M
    J --> M
    N --> O["Product metadata and downloads"]
```

## Why this architecture works

- The API layer stays thin.
- The raster-risk pipeline is separate from FastAPI.
- Demo mode and live mode can share the same output shape.
- Export code is separate from scoring code.
- Evaluation metrics are separate from the product UI.
- Storage adapters support PostGIS and Qdrant without forcing them on every local run.
- Copernicus integration is split into public search and authenticated downloads.

## Current local flow

1. The user submits an AOI.
2. The app creates deterministic satellite-like raster layers.
3. The pipeline detects current water, newly flooded water, built-up expansion, vegetation stress, and exposure zones.
4. The masks are cleaned.
5. Risk regions are converted into vector features.
6. Risk is scored.
7. A decision report recommends the review path.
8. The explanation layer summarizes the result.
9. The dashboard renders the polygons and metrics.

## Live satellite flow

1. The user submits an AOI and event date.
2. The app creates before/after Sentinel-1 and Sentinel-2 STAC searches.
3. The app searches the open STAC catalog.
4. The app picks usable scenes.
5. The live raster layer reads green and NIR bands when `rasterio` is installed.
6. NDWI is calculated from real bands.
7. The same detection, vector, scoring, export, and explanation layers are reused where the needed bands are available.

## Copernicus flow

1. The user searches Copernicus STAC or OData by AOI and date.
2. STAC search can run publicly.
3. OData product search returns product IDs and names.
4. Token checks and product downloads require `COPERNICUS_USERNAME` and `COPERNICUS_PASSWORD`.
5. Downloaded products go into `downloads/copernicus/`.
