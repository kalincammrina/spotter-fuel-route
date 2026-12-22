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


def _osrm_servers():
    cfg = settings.FUEL_ROUTE
    servers = [cfg["OSRM_BASE_URL"]] + list(cfg.get("OSRM_FALLBACK_URLS", []))
    return [u.rstrip("/") for u in servers if u]


def fetch_osrm_route(start, finish, stats=None):
    """One OSRM call; a second, mirror server is tried only if the first can't be reached."""
    cfg = settings.FUEL_ROUTE
    last_error = None
    for i, base in enumerate(_osrm_servers()):
        url = "%s/route/v1/driving/%.6f,%.6f;%.6f,%.6f" % (base, start.lng, start.lat, finish.lng, finish.lat)
        if i and stats is not None:  # get_route already counted the first call
            stats["routing_calls"] = stats.get("routing_calls", 0) + 1
        try:
            resp = requests.get(
                url,
                params={"overview": "full", "geometries": "geojson", "alternatives": "false", "steps": "false"},
                headers={"User-Agent": cfg["HTTP_USER_AGENT"]},
                timeout=cfg["HTTP_TIMEOUT_SECONDS"],
            )
            if resp.status_code >= 500 or resp.status_code == 429:
                raise requests.HTTPError(f"HTTP {resp.status_code}")
            data = resp.json()
        except (requests.RequestException, ValueError) as exc:
            log.warning("OSRM request to %s failed: %s", base, exc)
            last_error = exc
            continue
        if data.get("code") in {"NoRoute", "NoSegment"}:
            raise NoRouteFound("No drivable route between these locations")
        if data.get("code") != "Ok" or not data.get("routes"):
            log.warning("OSRM %s answered %s", base, data.get("code"))
            last_error = data.get("message") or data.get("code")
            continue
        r = data["routes"][0]
        return Route(r["distance"] / METERS_PER_MILE, r["duration"] / 3600.0, r["geometry"]["coordinates"])
    log.error("All routing servers failed, last error: %s", last_error)
    raise RoutingError("Routing service is unavailable, please try again")


def get_route(start, finish, stats=None):
    key = _cache_key(start, finish)
    route = cache.get(key)
    if route is not None:
        if stats is not None:
            stats["route_cache_hit"] = True
        return route
    if stats is not None:
        stats["routing_calls"] = stats.get("routing_calls", 0) + 1
    route = fetch_osrm_route(start, finish, stats)
    cache.set(key, route)
    return route
