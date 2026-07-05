from __future__ import annotations

from typing import Any


def sign_stac_item_if_possible(item: dict[str, Any]) -> dict[str, Any]:
    try:
        import planetary_computer
    except ModuleNotFoundError:
        return item

    signed = planetary_computer.sign(item)
    return signed if isinstance(signed, dict) else item


def planetary_computer_status() -> dict[str, object]:
    try:
        import planetary_computer
    except ModuleNotFoundError:
        return {
            "available": False,
            "message": (
                "planetary-computer is not installed. Public STAC search can still work, but "
                "some Microsoft Planetary Computer asset URLs may need signing before rasterio can read them."
            ),
        }

    return {
        "available": True,
        "version": getattr(planetary_computer, "__version__", "unknown"),
        "message": "planetary-computer is installed and can sign STAC asset URLs when needed.",
    }

