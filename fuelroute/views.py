import json
import logging
from urllib.parse import urlencode

from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods

from .services.geocoding import LocationError
from .services.routing import RoutingError
from .services.trip import TripError, plan_trip

log = logging.getLogger(__name__)


class BadRequest(Exception):
    status = 400


PLAN_ERRORS = (BadRequest, LocationError, RoutingError, TripError)


def _post_data(request):
    """A POST body may be JSON, form-data or x-www-form-urlencoded (Postman's other body tabs)."""
    content_type = request.content_type or ""
    if content_type in ("multipart/form-data", "application/x-www-form-urlencoded"):
        return request.POST
    raw = request.body.strip()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise BadRequest(
            "Request body must be JSON such as "
            '{"start": "Chicago, IL", "finish": "Denver, CO"}, or form fields start and finish'
        )
    if not isinstance(data, dict):
        raise BadRequest("Request body must be a JSON object")
    return data


def _params(request):
    """Read start/finish from the query string (GET) or the body (POST).

    For POST, any field missing from the body is also looked up in the query
    string, so a POST with only Params filled in works too.
    """
    data = request.GET
    if request.method == "POST":
        body = _post_data(request)
        data = {**request.GET.dict(), **{k: body.get(k) for k in body}}
    start = data.get("start")
    finish = data.get("finish") or data.get("end")
    if not start or not finish:
        raise BadRequest(
            "Both 'start' and 'finish' are required, e.g. "
            '{"start": "Chicago, IL", "finish": "Denver, CO"}'
        )
    corridor = data.get("corridor_miles")
    if corridor not in (None, ""):
        try:
            corridor = float(corridor)
        except (TypeError, ValueError):
            raise BadRequest("'corridor_miles' must be a number")
        limit = settings.FUEL_ROUTE["MAX_CORRIDOR_MILES"]
        if not 0 < corridor <= limit:
            raise BadRequest(f"'corridor_miles' must be greater than 0 and at most {limit}")
    else:
        corridor = None
    geometry = str(data.get("include_geometry", "true")).lower() not in {"false", "0", "no"}
    return str(start), str(finish), corridor, geometry


def _error(exc):
    return JsonResponse({"error": str(exc)}, status=getattr(exc, "status", 400))


@csrf_exempt
@require_http_methods(["GET", "POST"])
def route_view(request):
    """Plan a trip: route, cheapest fuel stops and total fuel cost."""
    try:
        start, finish, corridor, geometry = _params(request)
        result = plan_trip(start, finish, corridor, include_geometry=geometry, request=request)
    except PLAN_ERRORS as exc:
        return _error(exc)
    return JsonResponse(result, json_dumps_params={"indent": 2})


@require_GET
def route_map_view(request):
    """The same plan drawn on an interactive map. The route is cached, so no extra API call."""
    try:
        start, finish, corridor, _ = _params(request)
        result = plan_trip(start, finish, corridor, include_geometry=True, request=request)
    except PLAN_ERRORS as exc:
        return render(request, "fuelroute/error.html", {"error": str(exc)},
                      status=getattr(exc, "status", 400))
    return render(request, "fuelroute/map.html", {"result": result})


EXAMPLE_CITIES = [
    "Albuquerque, NM", "Amarillo, TX", "Atlanta, GA", "Austin, TX", "Baltimore, MD", "Billings, MT",
    "Birmingham, AL", "Boise, ID", "Boston, MA", "Charlotte, NC", "Chicago, IL", "Cincinnati, OH",
    "Cleveland, OH", "Dallas, TX", "Denver, CO", "Des Moines, IA", "Detroit, MI", "El Paso, TX",
    "Fargo, ND", "Houston, TX", "Indianapolis, IN", "Jacksonville, FL", "Kansas City, MO",
    "Las Vegas, NV", "Little Rock, AR", "Los Angeles, CA", "Louisville, KY", "Memphis, TN", "Miami, FL",
    "Milwaukee, WI", "Minneapolis, MN", "Nashville, TN", "New Orleans, LA", "New York, NY",
    "Oklahoma City, OK", "Omaha, NE", "Orlando, FL", "Philadelphia, PA", "Phoenix, AZ", "Pittsburgh, PA",
    "Portland, OR", "Portland, ME", "Redding, CA", "Reno, NV", "Richmond, VA", "Sacramento, CA",
    "Salt Lake City, UT", "San Antonio, TX", "San Diego, CA", "San Francisco, CA", "Seattle, WA",
    "Sioux Falls, SD", "Spokane, WA", "St. Louis, MO", "Tampa, FL", "Tucson, AZ", "Tulsa, OK",
    "Washington, DC", "Wichita, KS",
]


@require_GET
def ui_view(request):
    """A small planner page that calls the JSON API from the browser."""
    return render(request, "fuelroute/ui.html", {"cities": EXAMPLE_CITIES})


@require_GET
def index_view(request):
    return JsonResponse({
        "service": "Spotter fuel route API",
        "endpoints": {
            "GET|POST /api/route/": "JSON plan. Params: start, finish, "
                                    "corridor_miles (optional), include_geometry (optional)",
            "GET /api/route/map/": "Same plan drawn on an HTML map",
            "GET /": "Planner page: type a start and finish in the browser",
            "GET /health/": "Health check",
        },
        "example": request.build_absolute_uri(
            "/api/route/?" + urlencode({"start": "Los Angeles, CA", "finish": "New York, NY"})),
    }, json_dumps_params={"indent": 2})


@require_GET
def health_view(request):
    from .services.stations import get_station_index

    return JsonResponse({"status": "ok", "stations_loaded": len(get_station_index())})
