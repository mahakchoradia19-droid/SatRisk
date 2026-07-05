from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class BinaryMaskMetrics:
    true_positive: int
    false_positive: int
    false_negative: int
    true_negative: int
    precision: float
    recall: float
    f1: float
    iou: float


def compare_binary_masks(predicted: np.ndarray, reference: np.ndarray) -> BinaryMaskMetrics:
    if predicted.shape != reference.shape:
        raise ValueError("Predicted and reference masks must have the same shape.")

    predicted_bool = predicted.astype(bool)
    reference_bool = reference.astype(bool)

    tp = int(np.logical_and(predicted_bool, reference_bool).sum())
    fp = int(np.logical_and(predicted_bool, ~reference_bool).sum())
    fn = int(np.logical_and(~predicted_bool, reference_bool).sum())
    tn = int(np.logical_and(~predicted_bool, ~reference_bool).sum())

    precision = _safe_divide(tp, tp + fp)
    recall = _safe_divide(tp, tp + fn)
    f1 = _safe_divide(2 * precision * recall, precision + recall)
    iou = _safe_divide(tp, tp + fp + fn)

    return BinaryMaskMetrics(
        true_positive=tp,
        false_positive=fp,
        false_negative=fn,
        true_negative=tn,
        precision=round(precision, 4),
        recall=round(recall, 4),
        f1=round(f1, 4),
        iou=round(iou, 4),
    )


def metrics_to_dict(metrics: BinaryMaskMetrics) -> dict[str, int | float]:
    return {
        "true_positive": metrics.true_positive,
        "false_positive": metrics.false_positive,
        "false_negative": metrics.false_negative,
        "true_negative": metrics.true_negative,
        "precision": metrics.precision,
        "recall": metrics.recall,
        "f1": metrics.f1,
        "iou": metrics.iou,
    }


def _safe_divide(numerator: float, denominator: float) -> float:
    if denominator == 0:
        return 0.0
    return numerator / denominator

