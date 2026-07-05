from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from app.utils.geo import GeoJsonPolygon, sample_demo_aoi

RiskSensitivity = Literal["careful", "balanced", "aggressive"]


@dataclass(frozen=True)
class AnalysisParameters:
    water_threshold: float = 0.52
    built_up_threshold: float = 0.50
    vegetation_drop_threshold: float = 0.20
    minimum_flood_cells: int = 6
    minimum_change_cells: int = 8
    risk_sensitivity: RiskSensitivity = "balanced"


@dataclass(frozen=True)
class AnalysisRequest:
    asset_id: str
    asset_name: str
    aoi: GeoJsonPolygon
    analysis_mode: Literal["demo", "live"] = "demo"
    parameters: AnalysisParameters = field(default_factory=AnalysisParameters)


def parse_analysis_request(payload: dict[str, Any]) -> AnalysisRequest:
    params = payload.get("parameters") or {}
    return AnalysisRequest(
        asset_id=str(payload.get("asset_id") or "demo-asset"),
        asset_name=str(payload.get("asset_name") or "Demo Asset"),
        aoi=payload.get("aoi") or sample_demo_aoi(),
        analysis_mode=payload.get("analysis_mode", "demo"),
        parameters=AnalysisParameters(
            water_threshold=float(params.get("water_threshold", 0.52)),
            built_up_threshold=float(params.get("built_up_threshold", 0.50)),
            vegetation_drop_threshold=float(params.get("vegetation_drop_threshold", 0.20)),
            minimum_flood_cells=int(params.get("minimum_flood_cells", 6)),
            minimum_change_cells=int(params.get("minimum_change_cells", 8)),
            risk_sensitivity=params.get("risk_sensitivity", "balanced"),
        ),
    )


def demo_request_payload() -> dict[str, Any]:
    return {
        "asset_id": "warehouse-mumbai-demo",
        "asset_name": "Demo Warehouse",
        "aoi": sample_demo_aoi(),
        "analysis_mode": "demo",
        "parameters": {
            "water_threshold": 0.52,
            "built_up_threshold": 0.50,
            "vegetation_drop_threshold": 0.20,
            "minimum_flood_cells": 6,
            "minimum_change_cells": 8,
            "risk_sensitivity": "balanced",
        },
    }
