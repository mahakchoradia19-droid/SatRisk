# Interview Story

This is the short story to tell in interviews.

## One-line version

I built GeoRisk Copilot: a geospatial risk intelligence platform that turns satellite imagery into flood, built-up, vegetation, and exposure polygons, then returns asset-risk scores and plain-English explanations through a REST API.

## Simple version

Companies often need to know whether a property, road, warehouse, or farm is exposed to flooding, rapid construction, vegetation stress, or access disruption.

Raw satellite images are not enough because they are just pixels. My system converts those pixels into actual map objects like flood zones, built-up expansion zones, vegetation stress zones, and asset exposure zones, then calculates how risky the asset is.

## Technical version

- FastAPI exposes the analysis as a REST API.
- STAC search discovers open satellite scenes.
- Scene planning builds before/after Sentinel-1 and Sentinel-2 searches around an event date.
- Raster logic detects water, newly flooded areas, built-up expansion, vegetation stress, and overlapping exposure zones.
- Sentinel-2 live mode uses NDWI from real green and NIR bands.
- Sentinel-1 live mode uses radar backscatter so the project can handle cloudy flood events better.
- Copernicus Data Space is integrated for STAC search, OData product search, token checks, and credential-based product download.
- Vectorization converts raster masks into GeoJSON polygons.
- Risk scoring combines water, elevation, built-up, vegetation, rainfall-hotspot, and road-access signals.
- A decision report recommends whether the asset should go through standard review, monitoring, manual underwriting review, or field validation.
- A local RAG-style retriever explains the result using evidence snippets.
- Export helpers create GeoJSON, GeoPackage, and QGIS outputs.
- Evaluation metrics calculate IoU, precision, recall, and F1.
- PostGIS stores analysis runs and vector geometries, and Qdrant stores searchable explanation/evidence chunks.

## Why I built the demo layer first

I did not want the whole project to depend on one provider or one API key.

So the first layer uses deterministic satellite-like rasters. That means the API, UI, vector output, risk scoring, tests, and documentation all work before live imagery is connected.

That makes the project much easier to debug and much easier to extend.

## What I would say if asked about uniqueness

The base idea of flood detection from satellite images is not unique.

The strength of this project is the productization:

- clear API
- clean pipeline
- multi-layer vector outputs
- explainable risk score
- PostGIS and Qdrant storage
- dashboard
- tests
- documentation that a non-technical person can follow
