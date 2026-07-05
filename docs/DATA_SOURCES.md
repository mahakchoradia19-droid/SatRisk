# Data Sources

This project is built around open satellite data.

The first version uses deterministic demo rasters because that lets the full product work without account setup. The live version is designed to use STAC APIs.

## What is STAC

STAC means SpatioTemporal Asset Catalog.

In normal language, it is a standard way to search satellite images by:

- place
- date
- satellite collection
- cloud cover
- available bands/files

That is why it is a good foundation for this project. We do not want to hardcode one random data provider into the whole app.

## Planned live sources

### Sentinel-1

- Radar satellite data.
- Useful for flood detection because radar can work through clouds and at night.
- Important for monsoon or storm events where optical images may be cloudy.

### Sentinel-2

- Optical satellite data.
- Useful for water, vegetation, and built-up indicators.
- Good for NDWI, NDVI, and NDBI style analysis.

### Elevation data

- Useful for checking whether the AOI is low lying.
- Low elevation does not automatically mean flood, but it is an important risk signal.

### Rainfall data

- Useful for connecting the analysis to a storm event.
- Later we can add a recent rainfall feature so the system can say whether flooding happened after heavy rain.

## Why demo rasters first

This is not a shortcut. It is a good engineering step.

- It makes the API testable.
- It makes the UI testable.
- It makes risk scoring testable.
- It avoids wasting time debugging credentials while the core logic is still changing.
- It gives the same output shape that real satellite processing will return later.

Once the foundation is stable, live raster processing can replace the demo raster provider.

## Official STAC endpoints used by the code

- Microsoft Planetary Computer STAC:
  - `https://planetarycomputer.microsoft.com/api/stac/v1`

- Copernicus Data Space STAC:
  - `https://stac.dataspace.copernicus.eu/v1`

- Copernicus Data Space catalogue OData:
  - `https://catalogue.dataspace.copernicus.eu/odata/v1`

- Copernicus Data Space download OData:
  - `https://download.dataspace.copernicus.eu/odata/v1`

- Copernicus Data Space token endpoint:
  - `https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token`

## What needs to happen for real imagery

1. Search the STAC catalog for the AOI and date range.
2. Pick the best before and after scenes.
3. Download or stream the needed bands.
4. Reproject and crop them to the AOI.
5. Run water, vegetation, built-up, and exposure detection where the needed bands are available.
6. Convert detected risk layers to polygons.
7. Store the result in PostGIS.
8. Add explanation evidence to Qdrant.
9. Show the final result in the dashboard and QGIS.

## What is now implemented for the live path

- Scene planning for before and after the event date.
- Separate Sentinel-1 and Sentinel-2 search plans.
- Cloud-cover filtering for Sentinel-2 searches.
- Asset-key handling for common green and NIR band names.
- NDWI calculation from real green and NIR arrays.
- Optional rasterio preview reading when the geo extras are installed.
- `/api/analyze/live` for live Sentinel-2 before/after NDWI analysis.
- `/api/analyze/live-sar` for live Sentinel-1 RTC before/after radar analysis.
- Planetary Computer URL signing when `planetary-computer` is installed.
- Rasterio polygonization into real GeoJSON geometries.
- Copernicus STAC search.
- Copernicus OData product search.
- Copernicus token check.
- Copernicus product download when credentials are configured.
- Demo-mode multi-risk layers for flood, water extent, built-up expansion, vegetation stress, and exposure zones.

The next real upgrade is live DEM and rainfall ingestion, plus exact polygon masking for real rasters instead of bounding-box windows.
