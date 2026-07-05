from __future__ import annotations

import unittest

from app.qgis.pyqgis_bridge import pyqgis_status_dict
from app.satellite.planetary_computer import planetary_computer_status


class IntegrationStatusTests(unittest.TestCase):
    def test_pyqgis_status_is_honest_and_json_friendly(self) -> None:
        status = pyqgis_status_dict()

        self.assertIn("available", status)
        self.assertIn("message", status)
        self.assertIn("next_steps", status)

    def test_planetary_computer_status_is_json_friendly(self) -> None:
        status = planetary_computer_status()

        self.assertIn("available", status)
        self.assertIn("message", status)


if __name__ == "__main__":
    unittest.main()

