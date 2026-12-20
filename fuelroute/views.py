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


def _params(request):
    """Accept query parameters (GET) or a JSON body (POST)."""
    if request.method == "POST":
        try:
            data = json.loads(request.body or b"{}")
        except json.JSONDecodeError:
            raise BadRequest("Request body must be valid JSON")
        if not isinstance(data, dict):
            raise BadRequest("Request body must be a JSON object")
    else:
        data = request.GET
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


@require_GET
def index_view(request):
    return JsonResponse({
        "service": "Spotter fuel route API",
        "endpoints": {
            "GET|POST /api/route/": "JSON plan. Params: start, finish, "
                                    "corridor_miles (optional), include_geometry (optional)",
            "GET /api/route/map/": "Same plan drawn on an HTML map",
            "GET /health/": "Health check",
        },
        "example": request.build_absolute_uri(
            "/api/route/?" + urlencode({"start": "Los Angeles, CA", "finish": "New York, NY"})),
    }, json_dumps_params={"indent": 2})


@require_GET
def health_view(request):
    from .services.stations import get_station_index

    return JsonResponse({"status": "ok", "stations_loaded": len(get_station_index())})
