# QGIS Notes

There are two levels of QGIS support.

## Level 1: QGIS-readable export

This is implemented.

The app can create:

- `.geojson` risk vector files
- `.gpkg` GeoPackage vector files
- `.qgs` QGIS project files

That means someone can open the exported project in QGIS and inspect flood, built-up expansion, vegetation stress, and exposure-zone polygons.

## Level 2: PyQGIS direct integration

This means importing:

```python
import qgis.core
```

That is not safely available in the app `.venv` Python environment.

This is normal because PyQGIS comes from a QGIS installation. It is not usually installed like a normal pip package, and on macOS it often needs QGIS's own runtime paths.

The app now has:

```http
GET /api/integrations/status
```

This endpoint honestly reports whether `qgis.core` is available.

## Current install status

QGIS is installed at:

```text
/Applications/QGIS-final-4_0_3.app
```

The CLI exists at:

```text
/Applications/QGIS-final-4_0_3.app/Contents/MacOS/qgis_process
```

The backend status endpoint reports QGIS app/CLI availability separately from direct PyQGIS import availability.

## How to enable PyQGIS later

1. Install QGIS on the machine.
2. Run the app using QGIS's Python environment, or configure `PYTHONPATH` so Python can find QGIS modules.
3. Then add PyQGIS project styling and validation using `QgsApplication`, `QgsVectorLayer`, and `QgsProject`.

For this repo, the correct current claim is:

- QGIS-readable export is implemented.
- Direct PyQGIS library integration is status-checked but not active unless QGIS is installed.
