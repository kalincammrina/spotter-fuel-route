"""Small, vectorised geometry helpers (miles, WGS84 degrees)."""

import numpy as np

EARTH_RADIUS_MILES = 3958.7613


def haversine_miles(lat1, lng1, lat2, lng2):
    lat1, lng1, lat2, lng2 = map(np.radians, (lat1, lng1, lat2, lng2))
    a = (np.sin((lat2 - lat1) / 2) ** 2
         + np.cos(lat1) * np.cos(lat2) * np.sin((lng2 - lng1) / 2) ** 2)
    return 2 * EARTH_RADIUS_MILES * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))


def cumulative_miles(lats: np.ndarray, lngs: np.ndarray) -> np.ndarray:
    """Distance along a polyline from its first point, for every vertex."""
    seg = haversine_miles(lats[:-1], lngs[:-1], lats[1:], lngs[1:])
    return np.concatenate([[0.0], np.cumsum(seg)])


# Rough boxes for the 50 states (+DC). Good enough to reject non-US inputs.
US_BOXES = [
    (24.4, 49.5, -125.0, -66.9),   # contiguous US
    (51.0, 71.6, -180.0, -129.9),  # Alaska
    (18.8, 22.4, -160.4, -154.7),  # Hawaii
]


def in_usa(lat: float, lng: float) -> bool:
    return any(s <= lat <= n and w <= lng <= e for s, n, w, e in US_BOXES)


def decimate(coords, max_points):
    """Keep at most max_points vertices (always keeping both ends)."""
    coords = np.asarray(coords)
    if len(coords) <= max_points:
        return coords
    idx = np.round(np.linspace(0, len(coords) - 1, max_points)).astype(int)
    return coords[idx]
