from __future__ import annotations

import os
import unittest

from app.config.settings import get_settings


class SettingsTests(unittest.TestCase):
    def tearDown(self) -> None:
        for key in ["ENABLE_POSTGIS", "ENABLE_QDRANT", "STRICT_EXTERNAL_SERVICES"]:
            os.environ.pop(key, None)

    def test_boolean_settings_parse_common_true_values(self) -> None:
        os.environ["ENABLE_POSTGIS"] = "true"
        os.environ["ENABLE_QDRANT"] = "1"
        os.environ["STRICT_EXTERNAL_SERVICES"] = "yes"

        settings = get_settings()

        self.assertTrue(settings.enable_postgis)
        self.assertTrue(settings.enable_qdrant)
        self.assertTrue(settings.strict_external_services)

    def test_defaults_keep_external_services_off(self) -> None:
        settings = get_settings()

        self.assertFalse(settings.enable_postgis)
        self.assertFalse(settings.enable_qdrant)


if __name__ == "__main__":
    unittest.main()

