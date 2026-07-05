# API Guide

This project exposes a REST API.

You can run it in two ways:

1. The real FastAPI app.
2. The no-install demo server.

Both use the same main endpoint shape for analysis.

## Health check

```http
GET /health
```

Expected response:

```json
{
  "status": "ok"
}
```

## Get a demo request

```http
GET /api/demo-request
```

Use this when you want a ready-made payload.

## Run analysis

```http
POST /api/analyze
```

Body:

```json
{
  "asset_id": "warehouse-mumbai-demo",
  "asset_name": "Demo Warehouse",
  "aoi": {
    "type": "Polygon",
    "coordinates": [
      [
        [72.82, 19.02],
        [72.85, 19.02],
        [72.85, 19.05],
        [72.82, 19.05],
        [72.82, 19.02]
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

The API returns:

- the asset details
- the risk score
- the risk level
- the underwriter-style decision recommendation
- flood, built-up, vegetation, and exposure metrics
- GeoJSON vector polygons for every derived risk layer
- a plain-English explanation

## Run live Sentinel-2 analysis

```http
POST /api/analyze/live
```

Body:

```json
{
  "asset_id": "warehouse-mumbai-live",
  "asset_name": "Demo Warehouse Live Sentinel-2",
  "aoi": {
    "type": "Polygon",
    "coordinates": [
      [
        [72.82, 19.02],
        [72.85, 19.02],
        [72.85, 19.05],
        [72.82, 19.05],
        [72.82, 19.02]
      ]
    ]
  },
  "event_date": "2024-07-15",
  "days_before": 30,
  "days_after": 10,
  "limit": 5,
  "water_threshold": 0.2,
  "max_size": 256
}
```

This endpoint is the real satellite path.

It does these things:

- searches before and after Sentinel-2 scenes
- chooses usable scenes by cloud cover
- signs Planetary Computer assets when the helper package is installed
- reads green and NIR bands with `rasterio`
- calculates NDWI
- detects new water
- polygonizes the flood mask with `rasterio.features.shapes`

If `rasterio` is not installed, it returns a clear error instead of pretending the live analysis ran.

## Run live Sentinel-1 SAR analysis

```http
POST /api/analyze/live-sar
```

Body:

```json
{
  "asset_id": "warehouse-mumbai-live-sar",
  "asset_name": "Demo Warehouse Live Sentinel-1 SAR",
  "aoi": {
    "type": "Polygon",
    "coordinates": [
      [
        [72.82, 19.02],
        [72.85, 19.02],
        [72.85, 19.05],
        [72.82, 19.05],
        [72.82, 19.02]
      ]
    ]
  },
  "event_date": "2024-07-15",
  "days_before": 30,
  "days_after": 15,
  "limit": 5,
  "polarization": "vv",
  "backscatter_threshold_db": -14,
  "minimum_flood_pixels": 12,
  "max_size": 256
}
```

This endpoint is the radar path.

It does these things:

- searches before and after Sentinel-1 RTC scenes
- reads `VV` or `VH` radar assets with `rasterio`
- converts linear backscatter to dB
- treats very low backscatter as water
- detects newly appearing water
- removes tiny speckle components
- polygonizes the flood mask

This is important because Sentinel-2 optical imagery can be unusable during cloudy flood events.

## Check integration status

```http
GET /api/integrations/status
```

This tells you whether:

- PyQGIS is importable as `qgis.core`
- Planetary Computer URL signing is available
- Copernicus credentials are configured

## Copernicus status

```http
GET /api/copernicus/status
```

This reports:

- whether `COPERNICUS_USERNAME` is set
- whether `COPERNICUS_PASSWORD` is set
- which STAC, OData, download, and token endpoints are configured

## Copernicus token check

```http
POST /api/copernicus/token-check
```

This requires:

```text
COPERNICUS_USERNAME
COPERNICUS_PASSWORD
```

If the credentials are valid, the API returns a short token preview. It never returns the full token.

## Copernicus STAC search

```http
POST /api/copernicus/stac/search
```

Body:

```json
{
  "bbox": [72.7, 18.8, 73.1, 19.3],
  "date_range": "2024-07-01/2024-07-31",
  "collections": ["sentinel-2-l2a"],
  "limit": 5,
  "cloud_cover_lte": 80
}
```

This uses the Copernicus Data Space STAC endpoint.

## Copernicus OData product search

```http
POST /api/copernicus/products/search
```

Body:

```json
{
  "bbox": [72.7, 18.8, 73.1, 19.3],
  "date_start": "2024-07-01T00:00:00.000Z",
  "date_end": "2024-07-31T23:59:59.999Z",
  "collection_name": "SENTINEL-2",
  "limit": 5
}
```

This searches Copernicus product metadata through OData.

## Copernicus product download

```http
POST /api/copernicus/products/download
```

Body:

```json
{
  "product_id": "PUT-COPERNICUS-PRODUCT-UUID-HERE",
  "output_dir": "downloads/copernicus"
}
```

This needs Copernicus credentials. The API downloads the product ZIP into `downloads/copernicus/`.

## Export GeoJSON

```http
POST /api/export/geojson
```

Use the same body as `/api/analyze`.

The API creates a `.geojson` file under `exports/` and also returns the GeoJSON in the response.

## Export GeoPackage

```http
POST /api/export/geopackage
```

Use the same body as `/api/analyze`.

The API creates a `.gpkg` file under `exports/`. This is useful for GIS tools because GeoPackage is a real geospatial file format, not just API JSON.

## Export QGIS project

```http
POST /api/export/qgis
```

Use the same body as `/api/analyze`.

The API creates:

- a `.geojson` vector file
- a `.qgs` QGIS project file

This is useful because a geospatial reviewer can open the result directly in QGIS.

## Evaluate predicted flood masks

```http
POST /api/evaluate
```

Body:

```json
{
  "predicted_mask": [[1, 1, 0], [0, 1, 0]],
  "reference_mask": [[1, 0, 0], [0, 1, 1]]
}
```

The API returns:

- precision
- recall
- F1
- IoU
- true positives
- false positives
- false negatives
- true negatives

This matters because a serious project should be able to say how well the flood detection worked.

## Plan satellite searches

```http
POST /api/satellite/plan
```

Body:

```json
{
  "aoi": {
    "type": "Polygon",
    "coordinates": [
      [
        [72.82, 19.02],
        [72.85, 19.02],
        [72.85, 19.05],
        [72.82, 19.05],
        [72.82, 19.02]
      ]
    ]
  },
  "event_date": "2024-07-15",
  "days_before": 30,
  "days_after": 10,
  "limit": 8
}
```

The API returns four planned searches:

- before Sentinel-1
- after Sentinel-1
- before Sentinel-2
- after Sentinel-2

The point is to make the live satellite workflow explicit instead of hiding it inside one messy function.

## Search satellite scenes

```http
POST /api/satellite/search
```

Body:

```json
{
  "bbox": [72.7, 18.8, 73.1, 19.3],
  "date_range": "2024-07-01/2024-07-31",
  "collections": ["sentinel-2-l2a"],
  "limit": 5,
  "cloud_cover_lte": 80
}
```

This endpoint searches a STAC catalog.

It does not download and process the real imagery yet. That is the next layer. The reason I separated search first is simple: first we should reliably find the right satellite scenes, and only after that we should download bands, align rasters, and run the real flood model.

## Auth

Local development:

- Leave `API_KEY` empty.
- The API is open locally.

Production:

- Set `API_KEY`.
- Send it as a header:

```http
X-API-Key: your-secret-key
```
