from __future__ import annotations

import os
import unittest

from app.auth.api_key import check_api_key


class AuthTests(unittest.TestCase):
    def tearDown(self) -> None:
        os.environ.pop("API_KEY", None)

    def test_auth_allows_requests_when_no_key_is_configured(self) -> None:
        os.environ.pop("API_KEY", None)
        self.assertTrue(check_api_key(None))

    def test_auth_rejects_wrong_key_when_key_is_configured(self) -> None:
        os.environ["API_KEY"] = "secret"
        self.assertFalse(check_api_key("wrong"))
        self.assertTrue(check_api_key("secret"))


if __name__ == "__main__":
    unittest.main()

