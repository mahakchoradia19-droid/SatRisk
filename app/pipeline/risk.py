from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

RiskLevel = Literal["low", "moderate", "high", "severe"]


@dataclass(frozen=True)
class RiskScore:
    score: int
    level: RiskLevel
    main_reasons: list[str]
    # Share of the model's total weight that was actually measured for this run.
    # The SAR and optical live pipelines only produce the two water metrics, so
    # they come back around 0.42 and the score is scaled accordingly.
    coverage: float = 1.0
    unmeasured: tuple[str, ...] = ()


def risk_level(score: int) -> RiskLevel:
    if score >= 80:
        return "severe"
    if score >= 60:
        return "high"
    if score >= 35:
        return "moderate"
    return "low"


def calculate_risk_score(metrics: dict[str, float], sensitivity: str = "balanced") -> RiskScore:
    weights = {
        "careful": {
            "current_water_ratio": 14,
            "new_water_ratio": 28,
            "low_elevation_overlap": 17,
            "built_up_overlap": 10,
            "road_exposure": 10,
            "built_up_expansion_ratio": 6,
            "vegetation_stress_ratio": 5,
            "asset_exposure_ratio": 10,
        },
        "balanced": {
            "current_water_ratio": 13,
            "new_water_ratio": 29,
            "low_elevation_overlap": 15,
            "built_up_overlap": 12,
            "road_exposure": 10,
            "built_up_expansion_ratio": 7,
            "vegetation_stress_ratio": 5,
            "asset_exposure_ratio": 9,
        },
        "aggressive": {
            "current_water_ratio": 11,
            "new_water_ratio": 34,
            "low_elevation_overlap": 13,
            "built_up_overlap": 12,
            "road_exposure": 8,
            "built_up_expansion_ratio": 8,
            "vegetation_stress_ratio": 5,
            "asset_exposure_ratio": 9,
        },
    }.get(sensitivity, {})

    if not weights:
        weights = {
            "current_water_ratio": 13,
            "new_water_ratio": 29,
            "low_elevation_overlap": 15,
            "built_up_overlap": 12,
            "road_exposure": 10,
            "built_up_expansion_ratio": 7,
            "vegetation_stress_ratio": 5,
            "asset_exposure_ratio": 9,
        }

    # Only score against the metrics this pipeline actually produced. A metric
    # that is absent means "we could not measure it", which is not the same as
    # "we measured it and it was zero" - and treating the two the same is what
    # capped the live endpoints at 42/100, since they supply 2 of the 8 signals
    # and the other 6 were being counted as clean.
    measured = {name: weight for name, weight in weights.items() if name in metrics}
    if not measured:
        return RiskScore(
            score=0,
            level="low",
            main_reasons=[],
            coverage=0.0,
            unmeasured=tuple(weights),
        )

    measured_weight = sum(measured.values())
    total_weight = sum(weights.values())
    normalized_metrics = _normalize_for_asset_risk(metrics)

    raw_score = 0.0
    for metric_name, weight in measured.items():
        raw_score += normalized_metrics[metric_name] * weight

    # Rescale onto the full 0-100 range so a site that saturates every signal we
    # *can* see still reads as severe. The caller gets `coverage` to judge how
    # much of the model stood behind that number.
    score = int(round(raw_score * total_weight / measured_weight))
    score = max(0, min(100, score))

    reasons = _main_reasons(metrics)
    return RiskScore(
        score=score,
        level=risk_level(score),
        main_reasons=reasons,
        coverage=round(measured_weight / total_weight, 3),
        unmeasured=tuple(name for name in weights if name not in metrics),
    )


_METRIC_CAPS = {
    "current_water_ratio": 0.25,
    "new_water_ratio": 0.16,
    "low_elevation_overlap": 0.08,
    "built_up_overlap": 0.10,
    "road_exposure": 0.12,
    "built_up_expansion_ratio": 0.06,
    "vegetation_stress_ratio": 0.08,
    "asset_exposure_ratio": 0.10,
}


def _normalize_for_asset_risk(metrics: dict[str, float]) -> dict[str, float]:
    return {
        metric_name: min(1.0, max(0.0, metrics[metric_name]) / cap)
        for metric_name, cap in _METRIC_CAPS.items()
        if metric_name in metrics
    }


def _main_reasons(metrics: dict[str, float]) -> list[str]:
    ranked = [
        ("new flood water was detected", metrics.get("new_water_ratio", 0)),
        ("the affected area is low lying", metrics.get("low_elevation_overlap", 0)),
        ("built-up land is exposed", metrics.get("built_up_overlap", 0)),
        ("road access may be affected", metrics.get("road_exposure", 0)),
        ("recent built-up expansion is visible", metrics.get("built_up_expansion_ratio", 0)),
        ("vegetation stress is visible", metrics.get("vegetation_stress_ratio", 0)),
        ("multiple exposure signals overlap", metrics.get("asset_exposure_ratio", 0)),
        ("current water coverage is elevated", metrics.get("current_water_ratio", 0)),
    ]
    ranked.sort(key=lambda item: item[1], reverse=True)
    return [reason for reason, value in ranked if value > 0.08][:3]
