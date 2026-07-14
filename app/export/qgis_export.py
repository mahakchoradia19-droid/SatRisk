from __future__ import annotations

from html import escape
from pathlib import Path
from typing import Any

from app.export.geojson_export import save_geojson_export


def make_qgis_project_xml(analysis: dict[str, Any], geojson_path: str | Path) -> str:
    asset_name = escape(analysis["asset"]["asset_name"])
    risk_level = escape(analysis["risk"]["level"])
    risk_score = analysis["risk"]["score"]
    geojson_absolute_path = escape(str(Path(geojson_path).resolve()))

    return f"""<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>
<qgis version="3.34" projectname="SatRisk - {asset_name}">
  <title>SatRisk - {asset_name}</title>
  <layer-tree-group name="" checked="Qt::Checked" expanded="1">
    <layer-tree-layer name="SatRisk vector layers - {risk_level} risk" checked="Qt::Checked" expanded="1" source="{geojson_absolute_path}" providerKey="ogr" />
  </layer-tree-group>
  <projectMetadata>
    <identifier>{escape(analysis["asset"]["asset_id"])}</identifier>
    <abstract>This QGIS project points to flood, water, built-up, vegetation, and exposure vectors for {asset_name}. Risk score: {risk_score}/100. Risk level: {risk_level}.</abstract>
  </projectMetadata>
  <mapcanvas name="theMapCanvas" annotationsVisible="1">
    <units>degrees</units>
  </mapcanvas>
  <projectlayers>
    <maplayer type="vector" geometry="Polygon" hasScaleBasedVisibilityFlag="0" minScale="100000000" maxScale="0">
      <id>satrisk_vector_layers</id>
      <datasource>{geojson_absolute_path}</datasource>
      <keywordList>
        <value>flood</value>
        <value>built-up</value>
        <value>vegetation</value>
        <value>asset-risk</value>
        <value>satellite</value>
      </keywordList>
      <layername>SatRisk vector layers - {risk_level} risk</layername>
      <srs>
        <spatialrefsys>
          <authid>EPSG:4326</authid>
        </spatialrefsys>
      </srs>
      <provider encoding="UTF-8">ogr</provider>
      <renderer-v2 type="singleSymbol">
        <symbols>
          <symbol type="fill" name="0" alpha="0.72">
            <layer class="SimpleFill" enabled="1">
              <prop k="color" v="33,102,172,130"/>
              <prop k="outline_color" v="18,73,124,255"/>
              <prop k="outline_width" v="0.5"/>
            </layer>
          </symbol>
        </symbols>
      </renderer-v2>
    </maplayer>
  </projectlayers>
</qgis>
"""


def save_qgis_project(analysis: dict[str, Any], output_dir: str | Path = "exports") -> dict[str, Path]:
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    geojson_path = save_geojson_export(analysis, output_path)
    project_path = output_path / geojson_path.name.replace(".geojson", ".qgs")
    project_path.write_text(make_qgis_project_xml(analysis, geojson_path), encoding="utf-8")
    return {"geojson_path": geojson_path, "qgis_project_path": project_path}
