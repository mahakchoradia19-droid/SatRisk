from __future__ import annotations

import os


def expected_api_key() -> str | None:
    value = os.getenv("API_KEY", "").strip()
    return value or None


def auth_is_enabled() -> bool:
    return expected_api_key() is not None


def check_api_key(provided_key: str | None) -> bool:
    expected = expected_api_key()
    if expected is None:
        return True
    return provided_key == expected


def auth_status() -> dict[str, bool]:
    return {"api_key_required": auth_is_enabled()}

