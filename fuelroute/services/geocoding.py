"""Resolve a start/finish string to coordinates.

Order of attempts (the first two never leave the process):
1. "lat,lng" coordinates.
2. "City, ST" / "City, State" against the bundled US city list.
3. Optional fallback to the free Nominatim geocoder (one HTTP call, cached).
"""

import logging
import re
from dataclasses import dataclass

import requests
from django.conf import settings
from django.core.cache import cache

from fuelroute.models import City
from fuelroute.text import US_STATE_CODES, normalize_city

from .geo import in_usa

log = logging.getLogger(__name__)

LATLNG_RE = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")
COUNTRY_SUFFIX_RE = re.compile(r",?\s*(USA|U\.S\.A\.|US|U\.S\.|UNITED STATES( OF AMERICA)?)\s*$", re.I)


class LocationError(Exception):
    status = 400


class LocationNotFound(LocationError):
    status = 404


class GeocoderUnavailable(LocationError):
    status = 502


@dataclass
class Location:
    query: str
    label: str
    lat: float
    lng: float
    source: str  # "coordinates" | "city_db" | "nominatim"

    def as_dict(self):
        return {"query": self.query, "label": self.label, "lat": round(self.lat, 6),
                "lng": round(self.lng, 6), "source": self.source}


_state_names = None


def _state_name_map():
    global _state_names
    if _state_names is None:
        _state_names = {
            name.upper(): code
            for code, name in City.objects.values_list("state_code", "state_name").distinct()
        }
    return _state_names


def _parse_state(token):
    t = token.strip().upper().replace(".", "")
    if t in US_STATE_CODES:
        return t
    return _state_name_map().get(t)


def _lookup_city(query):
    q = COUNTRY_SUFFIX_RE.sub("", query.strip())
    if "," in q:
        city, state_part = q.rsplit(",", 1)
        # Drop a trailing ZIP code ("Austin, TX 78701").
        state_part = re.sub(r"\s+\d{5}(-\d{4})?$", "", state_part.strip())
    else:
        parts = q.rsplit(" ", 1)
        if len(parts) != 2:
            return None
        city, state_part = parts
    state = _parse_state(state_part)
    if not state:
        return None
    norm = normalize_city(city)
    row = (City.objects.filter(state_code=state, name_norm=norm)
           .values_list("name", "latitude", "longitude").first())
    if row is None:
        return None
    return Location(query, f"{row[0]}, {state}", row[1], row[2], "city_db")


def _nominatim(query):
    cfg = settings.FUEL_ROUTE
    try:
        resp = requests.get(
            cfg["NOMINATIM_URL"],
            params={"q": query, "format": "jsonv2", "countrycodes": "us", "limit": 1},
            headers={"User-Agent": cfg["HTTP_USER_AGENT"]},
            timeout=cfg["HTTP_TIMEOUT_SECONDS"],
        )
        resp.raise_for_status()
        results = resp.json()
    except (requests.RequestException, ValueError) as exc:
        log.warning("Nominatim lookup failed for %r: %s", query, exc)
        raise GeocoderUnavailable(f"Could not geocode {query!r}: geocoding service unavailable")
    if not results:
        return None
    r = results[0]
    return Location(query, r.get("display_name", query), float(r["lat"]), float(r["lon"]), "nominatim")


def geocode(query, stats=None):
    """Return a Location inside the USA. `stats` (dict) counts external calls."""
    if not isinstance(query, str) or not query.strip():
        raise LocationError("Location must be a non-empty string")
    query = query.strip()

    m = LATLNG_RE.match(query)
    if m:
        lat, lng = float(m.group(1)), float(m.group(2))
        if not (-90 <= lat <= 90 and -180 <= lng <= 180):
            raise LocationError(f"Invalid coordinates: {query!r}")
        loc = Location(query, f"{lat:.5f}, {lng:.5f}", lat, lng, "coordinates")
    else:
        loc = _lookup_city(query)
        if loc is None:
            key = "geocode:" + normalize_city(query).replace(" ", "_")[:200]
            loc = cache.get(key)
            if loc is None:
                if not settings.FUEL_ROUTE["GEOCODER_FALLBACK"]:
                    raise LocationNotFound(
                        f"Unknown location {query!r}. Use 'City, ST' or 'lat,lng'.")
                if stats is not None:
                    stats["geocoding_calls"] = stats.get("geocoding_calls", 0) + 1
                loc = _nominatim(query)
                if loc is None:
                    raise LocationNotFound(f"Could not find {query!r} in the USA")
                cache.set(key, loc)
    if not in_usa(loc.lat, loc.lng):
        raise LocationError(f"{query!r} is outside the USA")
    return loc
