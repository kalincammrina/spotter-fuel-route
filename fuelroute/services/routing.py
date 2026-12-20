"""Driving route from the free OSRM API (OpenStreetMap data, no API key).

One HTTP call returns the distance, the duration and the full route geometry.
Results are cached by rounded coordinates, so a repeat request (or the map
page for a route just requested) does not call OSRM again.
"""

import logging
from dataclasses import dataclass

import numpy as np
import requests
from django.conf import settings
from django.core.cache import cache

log = logging.getLogger(__name__)

METERS_PER_MILE = 1609.344


class RoutingError(Exception):
    status = 502


class NoRouteFound(RoutingError):
    status = 422


@dataclass
class Route:
    distance_miles: float
    duration_hours: float
    coordinates: np.ndarray  # shape (n, 2): [lng, lat] rows, GeoJSON order as OSRM returns

    def __post_init__(self):
        # A float array pickles ~100x faster than nested lists, which keeps cache reads cheap.
        self.coordinates = np.asarray(self.coordinates, dtype=float)


def _cache_key(start, finish):
    return "route:%.4f,%.4f;%.4f,%.4f" % (start.lat, start.lng, finish.lat, finish.lng)


def fetch_osrm_route(start, finish):
    cfg = settings.FUEL_ROUTE
    url = "%s/route/v1/driving/%.6f,%.6f;%.6f,%.6f" % (
        cfg["OSRM_BASE_URL"].rstrip("/"), start.lng, start.lat, finish.lng, finish.lat)
    try:
        resp = requests.get(
            url,
            params={"overview": "full", "geometries": "geojson", "alternatives": "false", "steps": "false"},
            headers={"User-Agent": cfg["HTTP_USER_AGENT"]},
            timeout=cfg["HTTP_TIMEOUT_SECONDS"],
        )
        data = resp.json()
    except (requests.RequestException, ValueError) as exc:
        log.warning("OSRM request failed: %s", exc)
        raise RoutingError("Routing service is unavailable, please try again")
    if data.get("code") != "Ok" or not data.get("routes"):
        if data.get("code") in {"NoRoute", "NoSegment"}:
            raise NoRouteFound("No drivable route between these locations")
        raise RoutingError(f"Routing service error: {data.get('message') or data.get('code')}")
    r = data["routes"][0]
    return Route(r["distance"] / METERS_PER_MILE, r["duration"] / 3600.0, r["geometry"]["coordinates"])


def get_route(start, finish, stats=None):
    key = _cache_key(start, finish)
    route = cache.get(key)
    if route is not None:
        if stats is not None:
            stats["route_cache_hit"] = True
        return route
    if stats is not None:
        stats["routing_calls"] = stats.get("routing_calls", 0) + 1
    route = fetch_osrm_route(start, finish)
    cache.set(key, route)
    return route
