from __future__ import annotations

from typing import Any

# Damage ratios (share of asset value lost in a flood year) by exposure band.
# Indicative values in line with published flood vulnerability curves for
# commercial/industrial property; refined per category below.
BASE_DAMAGE_RATIOS = {"low": 0.02, "moderate": 0.06, "high": 0.14, "severe": 0.28}

CATEGORY_FACTORS = {
    # Ground-level stock and machinery lose more than elevated or hardened assets.
    "warehouse": 1.2,
    "depot": 1.1,
    "hub": 1.0,
    "factory": 1.15,
    "branch": 0.85,
    "office": 0.7,
    "unspecified": 1.0,
}


def estimate_flood_financials(
    asset_value: float,
    annual_flood_probability: float,
    risk_level: str,
    terrain: dict[str, Any] | None = None,
    category: str = "unspecified",
    flood_extent: float | None = None,
) -> dict[str, Any]:
    """Translate satellite-derived flood evidence into indicative financial terms.

    Expected annual loss (EAL) = P(flood in a year) x damage ratio x asset value.
    The damage ratio starts from the observed risk band and is adjusted for terrain
    (low, flat sites flood deeper and drain slower -> higher damage per event) and
    asset category. This is an indicative screening model, not a hydraulic loss
    model — assumptions are returned so an underwriter can audit them.
    """
    asset_value = max(0.0, float(asset_value))
    probability = min(1.0, max(0.0, float(annual_flood_probability)))
    base_ratio = BASE_DAMAGE_RATIOS.get(risk_level, BASE_DAMAGE_RATIOS["moderate"])

    terrain_factor = 1.0
    terrain_notes: list[str] = []
    if terrain:
        low_lying = float(terrain.get("low_lying_fraction", 0.0))
        near_sea = float(terrain.get("near_sea_level_fraction", 0.0))
        flat = float(terrain.get("flat_terrain_fraction", 0.0))
        if near_sea > 0.3:
            terrain_factor += 0.30
            terrain_notes.append("large share of site within 2m of sea level (+30% damage per event)")
        if low_lying > 0.3:
            terrain_factor += 0.20
            terrain_notes.append("significant low-lying pockets where water pools (+20%)")
        if flat > 0.6:
            terrain_factor += 0.10
            terrain_notes.append("flat terrain drains slowly, extending inundation (+10%)")

    category_factor = CATEGORY_FACTORS.get(category.lower(), 1.0)

    # A "flood year" does not mean the whole site floods: scale severity by the
    # observed share of land that actually goes under water. Floor at 0.25 so a
    # small but recurrent flood footprint still registers.
    extent_factor = 1.0
    if flood_extent is not None:
        extent_factor = min(1.0, max(0.25, 0.25 + 1.5 * float(flood_extent)))

    damage_ratio = min(0.85, base_ratio * terrain_factor * category_factor * extent_factor)

    expected_annual_loss = probability * damage_ratio * asset_value
    # Severe-event loss: damage if a flood year turns out to be a bad one (2.5x the
    # typical event, capped at the vulnerability ceiling).
    probable_maximum_loss = min(0.85, damage_ratio * 2.5) * asset_value
    # Indicative pure premium with a standard 1.5x loading for expenses/uncertainty.
    premium_indication = expected_annual_loss * 1.5

    return {
        "asset_value": round(asset_value, 2),
        "annual_flood_probability": round(probability, 3),
        "damage_ratio_per_event": round(damage_ratio, 4),
        "expected_annual_loss": round(expected_annual_loss, 2),
        "probable_maximum_loss": round(probable_maximum_loss, 2),
        "premium_indication_annual": round(premium_indication, 2),
        "ten_year_expected_loss": round(expected_annual_loss * 10, 2),
        "loss_to_value_ratio": round(expected_annual_loss / asset_value, 5) if asset_value else 0.0,
        "assumptions": [
            f"Annual flood probability {probability:.1%} taken from observed flood years in the satellite record.",
            f"Base damage ratio {base_ratio:.0%} of asset value for a '{risk_level}' risk band.",
            f"Terrain adjustment x{terrain_factor:.2f}" + (f" ({'; '.join(terrain_notes)})" if terrain_notes else " (no terrain penalty)"),
            f"Category adjustment x{category_factor:.2f} for '{category}'.",
            (
                f"Severity scaled x{extent_factor:.2f} by the observed flooded-land extent ({flood_extent:.1%} of land)."
                if flood_extent is not None
                else "No observed flood-extent data; severity not extent-scaled."
            ),
            "Probable maximum loss assumes a severe event at 2.5x typical damage, capped at 85% of value.",
            "Premium indication = expected annual loss x 1.5 loading. Indicative screening only, not a quote.",
        ],
    }
