# Roadmap

This is the practical order I would follow.

## Version 1: foundation

Status: done for the portfolio demo.

- Clean FastAPI structure.
- Local demo server.
- AOI input.
- Demo raster generation.
- Flood mask detection.
- Raster-to-vector conversion.
- Risk scoring.
- Built-up expansion detection.
- Vegetation stress detection.
- Asset exposure-zone generation.
- Underwriter-style decision report.
- Local explanation layer.
- Browser dashboard.
- Unit tests.
- Beginner-friendly README.
- GeoJSON export.
- GeoPackage export.
- QGIS project export.
- Evaluation metrics.
- Satellite scene planning.
- Optional live NDWI hooks.
- Live Sentinel-2 analysis endpoint.
- Live Sentinel-1 SAR analysis endpoint.
- Integration status endpoint.
- Copernicus STAC and OData backend routes.
- Production Docker stack with PostGIS and Qdrant.
- Async job endpoints.
- Storage health and readiness endpoints.

## Version 2: real satellite ingestion

- Use `/api/satellite/search` to find Sentinel-1 and Sentinel-2 scenes.
- Use `/api/satellite/plan` to build before/after searches around an event date.
- Use `/api/copernicus/stac/search` and `/api/copernicus/products/search` for Copernicus Data Space integration.
- Add full AOI crop and reprojection for GeoTIFF bands. First version done through raster windows.
- Add cloud filtering for Sentinel-2.
- Add before and after scene selection.
- Add real NDWI water detection. Done for Sentinel-2 when `rasterio` is installed.
- Add Sentinel-1 backscatter flood detection. First version done with Sentinel-1 RTC.

## Version 3: storage

- Save analysis runs into PostGIS. Done.
- Save vector polygons as real geospatial rows. Done.
- Save explanation chunks into Qdrant. Done.
- Add search by asset, city, risk level, and date.

## Version 4: QGIS and export

- Export risk polygons as GeoJSON. Done.
- Add a QGIS project template. Done.
- Export as GeoPackage. Done.
- Add styling so flood, roads, AOI, and risk zones are readable immediately.

## Version 5: evaluation

- Create a small labeled flood dataset.
- Compare predicted polygons to reference polygons.
- Add IoU, precision, recall, and F1.
- Basic metric functions are done.
- Show metrics in the README.

## Version 6: production polish

- Add background workers for heavy raster jobs.
- Add job status endpoints.
- Add caching.
- Add deployment docs.
- Add a 2-minute demo video.
