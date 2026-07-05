from __future__ import annotations

import math
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class EvidenceDocument:
    title: str
    text: str


DEFAULT_EVIDENCE = [
    EvidenceDocument(
        title="New water matters",
        text=(
            "New water after a storm is more important than permanent water because it can show "
            "temporary flooding, drainage failure, or waterlogging."
        ),
    ),
    EvidenceDocument(
        title="Low elevation matters",
        text=(
            "Low lying areas collect runoff faster and usually drain slower, so the same rainfall "
            "can create more asset risk there."
        ),
    ),
    EvidenceDocument(
        title="Built-up exposure matters",
        text=(
            "When flood water overlaps built-up zones, the business impact can be higher because "
            "buildings, equipment, stock, and people may be affected."
        ),
    ),
    EvidenceDocument(
        title="Road access matters",
        text=(
            "Even if a property is not fully flooded, nearby road disruption can still affect "
            "delivery, evacuation, repair, and insurance claims."
        ),
    ),
    EvidenceDocument(
        title="Built-up expansion matters",
        text=(
            "New construction or built-up expansion changes drainage, runoff, and exposure. For "
            "underwriting, recent growth near water or low elevation should be reviewed carefully."
        ),
    ),
    EvidenceDocument(
        title="Vegetation stress matters",
        text=(
            "A sharp vegetation drop after a flood window can point to crop stress, standing water, "
            "soil saturation, or site disturbance."
        ),
    ),
    EvidenceDocument(
        title="Overlapping signals matter",
        text=(
            "The strongest risk evidence is when independent layers agree: flood water, low "
            "elevation, road exposure, built-up areas, and recent rainfall hotspots."
        ),
    ),
]


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def _vector(text: str) -> dict[str, float]:
    counts: dict[str, float] = {}
    for token in _tokens(text):
        counts[token] = counts.get(token, 0.0) + 1.0
    return counts


def _cosine(left: dict[str, float], right: dict[str, float]) -> float:
    overlap = set(left) & set(right)
    dot = sum(left[key] * right[key] for key in overlap)
    left_norm = math.sqrt(sum(value * value for value in left.values()))
    right_norm = math.sqrt(sum(value * value for value in right.values()))
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return dot / (left_norm * right_norm)


class LocalEvidenceSearch:
    def __init__(self, documents: list[EvidenceDocument] | None = None):
        self.documents = documents or DEFAULT_EVIDENCE
        self._vectors = [_vector(f"{doc.title} {doc.text}") for doc in self.documents]

    def search(self, query: str, limit: int = 3) -> list[EvidenceDocument]:
        query_vector = _vector(query)
        scored = [
            (_cosine(query_vector, document_vector), document)
            for document, document_vector in zip(self.documents, self._vectors, strict=True)
        ]
        scored.sort(key=lambda item: item[0], reverse=True)
        return [document for score, document in scored[:limit] if score > 0]


def explain_risk(
    asset_name: str,
    risk_level: str,
    risk_score: int,
    metrics: dict[str, float],
    reasons: list[str],
) -> dict[str, object]:
    query = " ".join(reasons) or "flood risk low elevation road built-up water"
    evidence = LocalEvidenceSearch().search(query)

    summary = (
        f"{asset_name} is marked as {risk_level} risk with a score of {risk_score}/100. "
        f"The main signal is {', '.join(reasons) if reasons else 'limited flood exposure in this run'}."
    )

    bullets = [
        f"Current water covers about {metrics.get('current_water_ratio', 0) * 100:.1f}% of the analysis grid.",
        f"New flood-like water covers about {metrics.get('new_water_ratio', 0) * 100:.1f}% of the grid.",
        f"Low-elevation overlap is {metrics.get('low_elevation_overlap', 0) * 100:.1f}%.",
        f"Built-up exposure is {metrics.get('built_up_overlap', 0) * 100:.1f}%.",
        f"Road access exposure is {metrics.get('road_exposure', 0) * 100:.1f}%.",
    ]
    if "built_up_expansion_ratio" in metrics:
        bullets.append(
            f"Recent built-up expansion covers about {metrics.get('built_up_expansion_ratio', 0) * 100:.1f}% of the grid."
        )
    if "vegetation_stress_ratio" in metrics:
        bullets.append(
            f"Vegetation stress covers about {metrics.get('vegetation_stress_ratio', 0) * 100:.1f}% of the grid."
        )
    if "asset_exposure_ratio" in metrics:
        bullets.append(
            f"Overlapping asset exposure zones cover about {metrics.get('asset_exposure_ratio', 0) * 100:.1f}% of the grid."
        )

    return {
        "summary": summary,
        "plain_english_bullets": bullets,
        "retrieved_evidence": [{"title": item.title, "text": item.text} for item in evidence],
    }
