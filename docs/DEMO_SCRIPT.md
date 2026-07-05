# Demo Script

Use this when showing the project to someone in an interview.

## 30 second version

I built GeoRisk Copilot, a satellite asset-risk intelligence platform.

The user gives an asset boundary. The system detects flood-like water, built-up expansion, vegetation stress, and exposure zones, turns those pixels into vector polygons, calculates a risk score, and explains the result in plain language.

It also has a live satellite path: the API can plan before/after Sentinel searches and can search open STAC catalogs for real scenes.

## 2 minute walkthrough

1. Open the dashboard.

```text
http://127.0.0.1:8000
```

2. Click `Run Analysis`.

Say:

- This is the local deterministic demo mode.
- It keeps the product reliable without needing API keys during a live demo.
- The same response shape will be used when real satellite rasters are plugged in.

3. Point to the map.

Say:

- The map has separate vector layers for current water, new flood water, built-up expansion, vegetation stress, and exposure zones.
- These started as raster cells and were converted into map features.
- The features can be sent to another API, saved, or opened in GIS software.

4. Point to the score.

Say:

- The risk score combines new water, current water, low elevation, built-up exposure, built-up expansion, vegetation stress, rainfall hotspots, and road exposure.
- I used a saturation curve so a meaningful flood patch near an asset actually affects the score.
- The decision box turns that score into an underwriting-style action.

5. Click `Plan Scenes`.

Say:

- This creates before and after search plans for Sentinel-1 and Sentinel-2.
- Sentinel-1 is useful when clouds are present.
- Sentinel-2 is useful for water, vegetation, and built-up signals.

6. Click `Run Live Sentinel-1`.

Say:

- This uses actual open Sentinel-1 RTC radar assets.
- Radar is important because flood events are often cloudy.
- The system reads before and after `VV` backscatter, thresholds water-like low backscatter, removes small speckles, and creates flood polygons.

7. Click `Export GeoJSON` or `Export GeoPackage`.

Say:

- This creates proper geospatial vector files.
- A downstream app or map tool can use this directly.

8. Click `Export QGIS`.

Say:

- This creates a QGIS project file pointing to the risk vectors.
- A geospatial reviewer can open it and inspect the result.

9. Mention evaluation.

Say:

- I added IoU, precision, recall, and F1 so the model can be tested against labeled flood masks.
- That is important because map outputs need validation, not only nice visuals.

10. Click `Copernicus STAC` or `Copernicus Products`.

Say:

- This is connected to Copernicus Data Space.
- STAC search is public.
- Product download needs credentials, so it is controlled through environment variables.

## Strong ending

The base demo is intentionally stable. The live path is already shaped: STAC scene search, Copernicus Data Space search/download, rasterio reading, NDWI from Sentinel-2 bands, SAR backscatter from Sentinel-1, PostGIS for spatial storage, and Qdrant for explanation evidence.

The next step is adding live DEM and rainfall ingestion, then a small labelled validation dataset.
