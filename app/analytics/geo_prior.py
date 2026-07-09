from __future__ import annotations

"""Geographic flood-susceptibility prior — deterministic and fully offline.

This module encodes *where* floods happen, from published flood geography, as a
compact function of latitude/longitude. It powers two things:

1. Demo mode: the no-credential demo previously placed identical synthetic flood
   blobs at every location, so every asset scored the same. Feeding this prior
   into the demo makes scores vary by real geography — a delta warehouse reads
   high, an inland plateau site reads low — so the product demonstrates itself.

2. Cluster naming: the nearest named flood region labels accumulation clusters
   in portfolio analytics ("Brahmaputra Valley", "Mumbai coastal belt").

It is a *prior*, not a measurement — an honest illustrative model. The live and
deep pipelines still derive real risk from satellite imagery; this only shapes
the offline demo and names regions. The zones below are India's documented
flood hotspots (river deltas, monsoon-fed basins, low coastal metros); a smooth
tropical/coastal fallback keeps anywhere on Earth sensibly differentiated.
"""

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class FloodZone:
    name: str
    lat: float
    lon: float
    radius_km: float
    susceptibility: float  # peak prior at the zone centre, 0-1
    driver: str


# India's major flood-prone regions. Susceptibility reflects documented recurrence
# and severity (Brahmaputra/Ganges systems flood nearly every monsoon).
FLOOD_ZONES: tuple[FloodZone, ...] = (
    FloodZone("Brahmaputra Valley", 26.14, 91.74, 220, 0.96, "Brahmaputra river flooding, near-annual monsoon inundation"),
    FloodZone("Lower Assam & Barak", 24.8, 92.8, 150, 0.9, "Barak valley river flooding"),
    FloodZone("Ganges–Brahmaputra Delta", 22.2, 88.9, 200, 0.94, "tidal delta and Sundarbans, sea-level and river confluence"),
    FloodZone("Kosi–Bihar Plains", 25.9, 86.5, 200, 0.92, "Kosi and Ganga plains, embankment-breach flooding"),
    FloodZone("Mahanadi Delta (Odisha)", 20.3, 85.8, 160, 0.88, "Mahanadi delta and cyclone-driven coastal surge"),
    FloodZone("Godavari–Krishna Delta", 16.6, 81.4, 170, 0.85, "east-coast deltas, cyclone and river flooding"),
    FloodZone("Chennai Coast", 13.1, 80.25, 90, 0.86, "low coastal plain, urban drainage failure, NE monsoon"),
    FloodZone("Mumbai–Konkan Coast", 19.07, 72.87, 90, 0.85, "reclaimed low coastal land, extreme SW-monsoon rainfall"),
    FloodZone("Gujarat Coast (Tapi/Sabarmati)", 21.3, 72.8, 130, 0.8, "Tapi river and coastal Gujarat flooding"),
    FloodZone("Kerala Coast & Backwaters", 9.9, 76.4, 160, 0.83, "backwater and monsoon flooding, 2018-type events"),
    FloodZone("Yamuna–Delhi Basin", 28.6, 77.2, 90, 0.62, "Yamuna river flooding of the floodplain"),
    FloodZone("Kashmir–Jhelum Valley", 34.0, 74.8, 90, 0.66, "Jhelum basin flooding, 2014-type events"),
)

# India-subcontinent bounding box; outside it we lean on the generic fallback.
_INDIA_BBOX = (6.0, 68.0, 37.0, 98.0)  # lat_min, lon_min, lat_max, lon_max

# Major cities/metros used only to *name* accumulation clusters sensibly (an
# inland book should read "Bengaluru area", not the nearest coast). These carry
# no susceptibility — naming only. (name, lat, lon)
_PLACE_GAZETTEER: tuple[tuple[str, float, float], ...] = (
    ("Mumbai", 19.08, 72.88), ("Chennai", 13.08, 80.27), ("Kolkata", 22.57, 88.36),
    ("Guwahati", 26.14, 91.74), ("Delhi NCR", 28.61, 77.21), ("Bengaluru", 12.97, 77.59),
    ("Hyderabad", 17.39, 78.49), ("Pune", 18.52, 73.86), ("Ahmedabad", 23.03, 72.58),
    ("Surat", 21.17, 72.83), ("Jaipur", 26.91, 75.79), ("Nagpur", 21.15, 79.09),
    ("Lucknow", 26.85, 80.95), ("Patna", 25.59, 85.14), ("Bhopal", 23.26, 77.41),
    ("Indore", 22.72, 75.86), ("Kochi", 9.93, 76.27), ("Visakhapatnam", 17.69, 83.22),
    ("Bhubaneswar", 20.30, 85.82), ("Chandigarh", 30.73, 76.78), ("Raipur", 21.25, 81.63),
    ("Coimbatore", 11.02, 76.96), ("Vijayawada", 16.51, 80.65), ("Ranchi", 23.34, 85.31),
)


def nearest_place(lat: float, lon: float, max_km: float = 120.0) -> str:
    """Human-friendly area label for a point: nearest major city, else flood region."""
    best_name, best_dist = None, max_km
    for name, plat, plon in _PLACE_GAZETTEER:
        distance = _haversine_km(lat, lon, plat, plon)
        if distance < best_dist:
            best_name, best_dist = name, distance
    if best_name is not None:
        return f"{best_name} area"
    return str(nearest_region(lat, lon)["region"])


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(a))


def nearest_region(lat: float, lon: float) -> dict[str, float | str]:
    """Nearest named flood region and its distance in km (for labelling clusters)."""
    nearest = min(FLOOD_ZONES, key=lambda zone: _haversine_km(lat, lon, zone.lat, zone.lon))
    distance = _haversine_km(lat, lon, nearest.lat, nearest.lon)
    return {"region": nearest.name, "distance_km": round(distance, 1), "driver": nearest.driver}


def _generic_fallback(lat: float, lon: float) -> float:
    """A smooth, defensible baseline so anywhere on Earth is differentiated.

    Tropical/sub-tropical latitudes carry more monsoon/cyclone rainfall, so
    susceptibility falls off with absolute latitude. A gentle longitudinal ripple
    keeps neighbouring inland points from collapsing onto an identical value.
    """
    tropical = max(0.0, 1.0 - abs(lat) / 45.0)  # 1 at equator → 0 by 45°
    ripple = 0.06 * (math.sin(math.radians(lon) * 3) + 1) / 2
    return max(0.04, 0.10 + 0.30 * tropical + ripple)


def flood_susceptibility(lat: float, lon: float) -> dict[str, object]:
    """Flood susceptibility in [0,1] for a point, with the dominant driver.

    The result blends the strongest nearby flood-zone contribution (Gaussian
    falloff by distance) with the generic geographic baseline, so proximity to a
    documented flood region dominates while distant/inland points still vary.
    """
    zone_contribution = 0.0
    dominant: FloodZone | None = None
    for zone in FLOOD_ZONES:
        distance = _haversine_km(lat, lon, zone.lat, zone.lon)
        contribution = zone.susceptibility * math.exp(-((distance / zone.radius_km) ** 2))
        if contribution > zone_contribution:
            zone_contribution = contribution
            dominant = zone

    baseline = _generic_fallback(lat, lon)
    susceptibility = max(baseline, zone_contribution)
    susceptibility = min(1.0, susceptibility)

    if dominant is not None and zone_contribution >= 0.12:
        driver = dominant.driver
        region = dominant.name
    else:
        driver = "general monsoon and local drainage exposure"
        region = str(nearest_region(lat, lon)["region"])

    return {
        "susceptibility": round(susceptibility, 3),
        "band": _band(susceptibility),
        "dominant_driver": driver,
        "nearest_region": region,
        "in_india": _INDIA_BBOX[0] <= lat <= _INDIA_BBOX[2] and _INDIA_BBOX[1] <= lon <= _INDIA_BBOX[3],
    }


def _band(value: float) -> str:
    if value >= 0.75:
        return "very high"
    if value >= 0.5:
        return "high"
    if value >= 0.3:
        return "moderate"
    return "low"
