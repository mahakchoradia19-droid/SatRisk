from __future__ import annotations

import csv
import io
import math
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from app.utils.geo import GeoJsonPolygon, validate_polygon


class PortfolioValidationError(ValueError):
    """Raised when an uploaded portfolio cannot be parsed into assets."""


@dataclass
class PortfolioAsset:
    asset_id: str
    asset_name: str
    aoi: GeoJsonPolygon
    value: float = 0.0
    category: str = "unspecified"
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "asset_id": self.asset_id,
            "asset_name": self.asset_name,
            "aoi": self.aoi,
            "value": self.value,
            "category": self.category,
            "metadata": self.metadata,
        }


@dataclass
class Portfolio:
    portfolio_id: str
    name: str
    org_id: str
    assets: list[PortfolioAsset]
    created_at: str
    monitoring_enabled: bool = False
    analysis_mode: str = "demo"

    def to_dict(self, include_assets: bool = True) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "portfolio_id": self.portfolio_id,
            "name": self.name,
            "org_id": self.org_id,
            "asset_count": len(self.assets),
            "total_value": round(sum(asset.value for asset in self.assets), 2),
            "created_at": self.created_at,
            "monitoring_enabled": self.monitoring_enabled,
            "analysis_mode": self.analysis_mode,
        }
        if include_assets:
            payload["assets"] = [asset.to_dict() for asset in self.assets]
        return payload


def portfolio_from_dict(data: dict[str, Any]) -> Portfolio:
    return Portfolio(
        portfolio_id=data["portfolio_id"],
        name=data["name"],
        org_id=data.get("org_id", "default"),
        assets=[
            PortfolioAsset(
                asset_id=item["asset_id"],
                asset_name=item["asset_name"],
                aoi=item["aoi"],
                value=float(item.get("value", 0.0)),
                category=item.get("category", "unspecified"),
                metadata=item.get("metadata", {}),
            )
            for item in data.get("assets", [])
        ],
        created_at=data.get("created_at", _now()),
        monitoring_enabled=bool(data.get("monitoring_enabled", False)),
        analysis_mode=data.get("analysis_mode", "demo"),
    )


def aoi_from_point(lat: float, lon: float, buffer_km: float = 1.0) -> GeoJsonPolygon:
    """Build a square AOI polygon around a point, sized by a buffer in kilometers."""
    if lat < -90 or lat > 90 or lon < -180 or lon > 180:
        raise PortfolioValidationError(f"Point ({lat}, {lon}) is outside valid latitude/longitude bounds.")
    buffer_km = max(0.1, min(buffer_km, 50.0))
    lat_delta = buffer_km / 111.32
    lon_delta = buffer_km / (111.32 * max(0.1, abs(math.cos(math.radians(lat)))))
    return {
        "type": "Polygon",
        "coordinates": [
            [
                [lon - lon_delta, lat - lat_delta],
                [lon + lon_delta, lat - lat_delta],
                [lon + lon_delta, lat + lat_delta],
                [lon - lon_delta, lat + lat_delta],
                [lon - lon_delta, lat - lat_delta],
            ]
        ],
    }


def parse_portfolio_csv(text: str) -> list[PortfolioAsset]:
    """Parse a CSV upload into assets.

    Required columns: asset_id, asset_name, latitude, longitude.
    Optional columns: buffer_km, value, category.
    """
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise PortfolioValidationError("CSV upload is empty.")

    fields = {name.strip().lower() for name in reader.fieldnames}
    required = {"asset_id", "asset_name", "latitude", "longitude"}
    missing = required - fields
    if missing:
        raise PortfolioValidationError(
            f"CSV is missing required columns: {', '.join(sorted(missing))}. "
            "Required: asset_id, asset_name, latitude, longitude. "
            "Optional: buffer_km, value, category."
        )

    assets: list[PortfolioAsset] = []
    seen_ids: set[str] = set()
    for line_number, row in enumerate(reader, start=2):
        normalized = {key.strip().lower(): (value or "").strip() for key, value in row.items() if key}
        asset_id = normalized.get("asset_id", "")
        if not asset_id:
            raise PortfolioValidationError(f"Row {line_number}: asset_id is empty.")
        if asset_id in seen_ids:
            raise PortfolioValidationError(f"Row {line_number}: duplicate asset_id '{asset_id}'.")
        seen_ids.add(asset_id)
        try:
            lat = float(normalized["latitude"])
            lon = float(normalized["longitude"])
        except (KeyError, ValueError) as exc:
            raise PortfolioValidationError(f"Row {line_number}: latitude/longitude must be numbers.") from exc
        buffer_km = float(normalized.get("buffer_km") or 1.0)
        assets.append(
            PortfolioAsset(
                asset_id=asset_id,
                asset_name=normalized.get("asset_name") or asset_id,
                aoi=aoi_from_point(lat, lon, buffer_km),
                value=float(normalized.get("value") or 0.0),
                category=normalized.get("category") or "unspecified",
                metadata={"latitude": lat, "longitude": lon, "buffer_km": buffer_km},
            )
        )

    if not assets:
        raise PortfolioValidationError("CSV upload contains no asset rows.")
    return assets


def parse_portfolio_geojson(data: dict[str, Any]) -> list[PortfolioAsset]:
    """Parse a GeoJSON FeatureCollection of Polygon or Point features into assets."""
    if data.get("type") != "FeatureCollection" or not isinstance(data.get("features"), list):
        raise PortfolioValidationError("GeoJSON upload must be a FeatureCollection with a features list.")

    assets: list[PortfolioAsset] = []
    seen_ids: set[str] = set()
    for index, feature in enumerate(data["features"]):
        properties = feature.get("properties") or {}
        geometry = feature.get("geometry") or {}
        asset_id = str(properties.get("asset_id") or f"asset-{index + 1}")
        if asset_id in seen_ids:
            raise PortfolioValidationError(f"Feature {index}: duplicate asset_id '{asset_id}'.")
        seen_ids.add(asset_id)

        if geometry.get("type") == "Polygon":
            aoi = validate_polygon(geometry)
        elif geometry.get("type") == "Point":
            lon, lat = geometry.get("coordinates", [None, None])[:2]
            if lon is None or lat is None:
                raise PortfolioValidationError(f"Feature {index}: Point geometry needs [lon, lat].")
            aoi = aoi_from_point(float(lat), float(lon), float(properties.get("buffer_km") or 1.0))
        else:
            raise PortfolioValidationError(
                f"Feature {index}: geometry must be Polygon or Point, got {geometry.get('type')}."
            )

        assets.append(
            PortfolioAsset(
                asset_id=asset_id,
                asset_name=str(properties.get("asset_name") or asset_id),
                aoi=aoi,
                value=float(properties.get("value") or 0.0),
                category=str(properties.get("category") or "unspecified"),
                metadata={key: value for key, value in properties.items() if key not in {"asset_id", "asset_name", "value", "category"}},
            )
        )

    if not assets:
        raise PortfolioValidationError("GeoJSON upload contains no features.")
    return assets


def new_portfolio(name: str, org_id: str, assets: list[PortfolioAsset], analysis_mode: str = "demo") -> Portfolio:
    return Portfolio(
        portfolio_id=uuid.uuid4().hex[:12],
        name=name,
        org_id=org_id,
        assets=assets,
        created_at=_now(),
        analysis_mode=analysis_mode,
    )


def _now() -> str:
    return datetime.now(UTC).isoformat()
