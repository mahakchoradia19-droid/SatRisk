from __future__ import annotations

import unittest

import numpy as np

from app.pipeline.metrics import compare_binary_masks, metrics_to_dict


class MetricsTests(unittest.TestCase):
    def test_compare_binary_masks_returns_core_scores(self) -> None:
        predicted = np.array([[1, 1, 0], [0, 1, 0], [0, 0, 0]])
        reference = np.array([[1, 0, 0], [0, 1, 1], [0, 0, 0]])

        metrics = compare_binary_masks(predicted, reference)

        self.assertEqual(metrics.true_positive, 2)
        self.assertEqual(metrics.false_positive, 1)
        self.assertEqual(metrics.false_negative, 1)
        self.assertEqual(metrics.precision, 0.6667)
        self.assertEqual(metrics.recall, 0.6667)
        self.assertEqual(metrics.f1, 0.6667)
        self.assertEqual(metrics.iou, 0.5)

    def test_metrics_to_dict_is_json_friendly(self) -> None:
        metrics = compare_binary_masks(np.array([[1]]), np.array([[1]]))
        self.assertEqual(metrics_to_dict(metrics)["f1"], 1.0)


if __name__ == "__main__":
    unittest.main()

