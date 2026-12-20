"""Glue: geocode -> one routing call -> stations on the route -> cheapest plan."""

import time
from urllib.parse import urlencode

import numpy as np
from django.conf import settings
from django.urls import reverse

from .geo import cumulative_miles, decimate
from .geocoding import geocode
from .optimizer import UnreachableError, plan_fuel_stops
from .routing import get_route
from .stations import RouteStation, get_station_index


class TripError(Exception):
    status = 422


def _fill_gaps(candidates, total_miles, range_miles, lats, lngs, cum, fallback_price):
    """Insert estimated stops wherever listed stations are more than one tank apart."""
    prices = [c.station["price"] for c in candidates]
    price = float(np.mean(prices)) if prices else fallback_price
    spacing = 0.9 * range_miles  # leave a 10% reserve before the estimated stop
    out, warnings, prev = [], [], 0.0
    for nxt in [c.mile for c in candidates] + [total_miles]:
        if nxt - prev > range_miles:
            warnings.append(
                f"No station from the price list within reach between mile {prev:.0f} and mile {nxt:.0f}. "
                f"Stops marked estimated use the average listed price nearby (${price:.3f}/gal)."
            )
            pos = prev
            while nxt - pos > range_miles:
                pos += spacing
                lat, lng = float(np.interp(pos, cum, lats)), float(np.interp(pos, cum, lngs))
                out.append(RouteStation(
                    station={"opis_id": None, "name": "Unlisted station (estimated price)", "address": "",
                             "city": "", "state": "", "price": price, "retail_price": f"{price:.3f}",
                             "latitude": lat, "longitude": lng, "estimated": True},
                    mile=pos, off_route_miles=0.0, route_point=(lat, lng)))
        prev = max(prev, nxt)
    merged = sorted(list(candidates) + out, key=lambda r: (r.mile, r.station["price"]))
    return merged, warnings


def _money(x):
    return round(x + 1e-9, 2)


def plan_trip(start_query, finish_query, corridor_miles=None, include_geometry=True, request=None):
    cfg = settings.FUEL_ROUTE
    t0 = time.perf_counter()
    stats = {"geocoding_calls": 0, "routing_calls": 0, "route_cache_hit": False}

    start = geocode(start_query, stats)
    finish = geocode(finish_query, stats)
    t_geo = time.perf_counter()

    route = get_route(start, finish, stats)
    t_route = time.perf_counter()

    coords = route.coordinates
    lngs, lats = coords[:, 0], coords[:, 1]
    cum = cumulative_miles(lats, lngs)
    # Scale the polyline length to OSRM's road distance so mile markers match it.
    scale = route.distance_miles / cum[-1] if cum[-1] > 0 else 1.0
    cum = cum * scale

    index = get_station_index()
    range_miles, mpg = cfg["VEHICLE_RANGE_MILES"], cfg["VEHICLE_MPG"]
    requested = corridor_miles or cfg["DEFAULT_CORRIDOR_MILES"]
    corridors = [requested] + [c for c in cfg["CORRIDOR_FALLBACKS_MILES"] if c > requested]
    plan = candidates = used_corridor = None
    warnings = []
    for corridor in corridors:
        candidates = index.along_route(lats, lngs, corridor, cum=cum)
        try:
            plan = plan_fuel_stops(candidates, route.distance_miles, range_miles=range_miles, mpg=mpg)
            used_corridor = corridor
            break
        except UnreachableError:
            continue
    if plan is None:
        # Some stretches have no station from the price list at all (the file is
        # thin in a few states, e.g. California, and has none in Alaska or Hawaii).
        # Add estimated stops in those gaps so the trip still gets a full plan.
        used_corridor = corridors[-1]
        candidates, warnings = _fill_gaps(candidates, route.distance_miles, range_miles,
                                          lats, lngs, cum, index.mean_price)
        plan = plan_fuel_stops(candidates, route.distance_miles, range_miles=range_miles, mpg=mpg)
    t_plan = time.perf_counter()

    mpg = cfg["VEHICLE_MPG"]
    stops = []
    for n, s in enumerate(plan.stops, start=1):
        st = s.candidate.station
        stops.append({
            "stop": n,
            "opis_id": st["opis_id"],
            "name": st["name"],
            "address": st["address"],
            "city": st["city"],
            "state": st["state"],
            "price_per_gallon": round(s.price, 3),
            "mile_marker": round(s.mile, 1),
            "miles_from_previous_stop": round(s.mile - (plan.stops[n - 2].mile if n > 1 else 0.0), 1),
            "fuel_in_tank_on_arrival_gallons": round(s.fuel_before_gallons, 2),
            "gallons_purchased": round(s.gallons, 2),
            "cost": _money(s.cost),
            "location": {"lat": st["latitude"], "lng": st["longitude"], "precision": "city"},
            "route_point": {"lat": round(s.candidate.route_point[0], 6),
                            "lng": round(s.candidate.route_point[1], 6)},
            "distance_from_route_miles": round(s.candidate.off_route_miles, 1),
            "estimated": bool(st.get("estimated")),
        })

    result = {
        "start": start.as_dict(),
        "finish": finish.as_dict(),
        "route": {
            "distance_miles": round(route.distance_miles, 1),
            "duration_hours": round(route.duration_hours, 2),
            "provider": "OSRM (OpenStreetMap)",
        },
        "vehicle": {"range_miles": cfg["VEHICLE_RANGE_MILES"], "mpg": mpg,
                    "tank_gallons": cfg["VEHICLE_RANGE_MILES"] / mpg, "starts_with_full_tank": True},
        "fuel_summary": {
            "number_of_stops": len(stops),
            "total_gallons_purchased": round(plan.total_gallons, 2),
            "total_fuel_cost": _money(plan.total_cost),
            "average_price_paid": round(plan.total_cost / plan.total_gallons, 3) if plan.total_gallons else None,
            "fuel_used_for_trip_gallons": round(route.distance_miles / mpg, 2),
            "stations_considered": len(candidates),
            "corridor_miles": used_corridor,
            "estimated_stops": sum(1 for x in stops if x["estimated"]),
        },
        "warnings": warnings,
        "fuel_stops": stops,
    }
    if request is not None:
        params = {"start": start_query, "finish": finish_query}
        if corridor_miles:
            params["corridor_miles"] = corridor_miles
        result["map_url"] = request.build_absolute_uri(reverse("route-map") + "?" + urlencode(params))
    if include_geometry:
        result["route"]["geometry"] = {
            "type": "LineString",
            "coordinates": np.round(decimate(coords, cfg["MAX_GEOMETRY_POINTS"]), 5).tolist(),
        }
    t_end = time.perf_counter()
    result["meta"] = {
        "external_api_calls": stats["routing_calls"] + stats["geocoding_calls"],
        "routing_api_calls": stats["routing_calls"],
        "geocoding_api_calls": stats["geocoding_calls"],
        "route_from_cache": stats["route_cache_hit"],
        "timing_ms": {
            "geocoding": round((t_geo - t0) * 1000, 1),
            "routing": round((t_route - t_geo) * 1000, 1),
            "fuel_planning": round((t_plan - t_route) * 1000, 1),
            "total": round((t_end - t0) * 1000, 1),
        },
    }
    return result
