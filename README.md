# Spotter fuel route API

A Django API that takes a start and a finish location in the USA and returns:

- the driving route (GeoJSON line, plus a link to an interactive map),
- the cheapest places to fuel up along it, for a vehicle with a **500 mile range** at **10 mpg**,
- how many gallons to buy at each stop and the **total money spent on fuel**.

One request makes **one call** to the free routing API (OSRM). Everything else, including
geocoding the 6,600+ fuel stations, is done offline ahead of time, so the planning itself takes
around 15 ms for a coast-to-coast route.

## Quick start

Python 3.12 or newer.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py load_fuel_data      # loads cities + stations, about 2 seconds
python manage.py runserver
```

Then open:

```
http://127.0.0.1:8000/                     planner page: type a start and finish, see stops, cost and map
http://127.0.0.1:8000/api/route/?start=Los Angeles, CA&finish=New York, NY
http://127.0.0.1:8000/api/route/map/?start=Los Angeles, CA&finish=New York, NY
```

Run the tests with `python manage.py test fuelroute`.

In Postman, choose Import and pick `postman/spotter-fuel-route.postman_collection.json`, or
`postman/spotter-fuel-route.openapi.yaml` if your Postman version won't import the collection.
To test a deployed copy, change the collection's `base_url` variable to the server's address.

## API

### `GET /api/route/` or `POST /api/route/`

| Parameter | Required | Example | Notes |
|---|---|---|---|
| `start` | yes | `Los Angeles, CA` | `City, ST`, `City, State`, `lat,lng`, or a free-text US address |
| `finish` | yes | `New York, NY` | same formats |
| `corridor_miles` | no | `10` | how far from the route a station may be (default 10, max 50) |
| `include_geometry` | no | `false` | leave out the route line to make the response smaller |

POST takes the same fields in any of Postman's body formats: x-www-form-urlencoded,
form-data or raw JSON (with any Content-Type). Fields left out of the body are read from the
query string.

```bash
curl -X POST http://127.0.0.1:8000/api/route/ -d "start=Chicago, IL" -d "finish=Houston, TX"
curl -X POST http://127.0.0.1:8000/api/route/ \
  -H "Content-Type: application/json" \
  -d '{"start": "Chicago, IL", "finish": "Houston, TX"}'
```

Response (trimmed):

```json
{
  "start":  {"query": "Los Angeles, CA", "label": "Los Angeles, CA", "lat": 34.05, "lng": -118.24, "source": "city_db"},
  "finish": {"query": "New York, NY", "label": "New York, NY", "lat": 40.71, "lng": -74.01, "source": "city_db"},
  "route": {"distance_miles": 2790.4, "duration_hours": 40.9, "provider": "OSRM (OpenStreetMap)",
            "geometry": {"type": "LineString", "coordinates": [[-118.24, 34.05], "..."]}},
  "vehicle": {"range_miles": 500, "mpg": 10, "tank_gallons": 50, "starts_with_full_tank": true},
  "fuel_summary": {
    "number_of_stops": 8, "total_gallons_purchased": 229.0, "total_fuel_cost": 681.12,
    "average_price_paid": 2.974, "fuel_used_for_trip_gallons": 279.0,
    "stations_considered": 330, "corridor_miles": 10
  },
  "fuel_stops": [
    {"stop": 1, "opis_id": 12345, "name": "...", "address": "I-40, EXIT 165", "city": "Williams", "state": "AZ",
     "price_per_gallon": 3.219, "mile_marker": 440.0, "miles_from_previous_stop": 440.0,
     "fuel_in_tank_on_arrival_gallons": 6.0, "gallons_purchased": 16.6, "cost": 53.45,
     "location": {"lat": 35.25, "lng": -112.19, "precision": "city"},
     "route_point": {"lat": 35.25, "lng": -112.18}, "distance_from_route_miles": 0.4}
  ],
  "map_url": "http://127.0.0.1:8000/api/route/map/?start=Los+Angeles%2C+CA&finish=New+York%2C+NY",
  "meta": {"external_api_calls": 1, "routing_api_calls": 1, "geocoding_api_calls": 0, "route_from_cache": false,
           "timing_ms": {"geocoding": 1.3, "routing": 640.0, "fuel_planning": 14.8, "total": 657.0}}
}
```

The numbers above show the shape only; real values depend on the route OSRM returns.

Errors come back as `{"error": "..."}` with `400` (bad input or outside the USA), `404` (place
not found), `422` (no drivable route, for example Hawaii to the mainland) or `502` (routing service down).

### `GET /api/route/map/`

Same parameters. Returns an HTML page (Leaflet + OpenStreetMap tiles) with the route, the start and
finish, every fuel stop and a cost summary. It reuses the cached route, so opening the map right
after the JSON request makes no extra routing call. In Postman, open the `map_url` and use the
**Preview** tab.

### `GET /`

A planner page for people rather than API clients: type a start and finish (or pick an example),
and it calls `/api/route/` from the browser and shows the totals, an OpenStreetMap map and the stops.

### `GET /api/`

A short JSON description of the endpoints.

### `GET /health/`

`{"status": "ok", "stations_loaded": 6626}`

## How it works

1. **Stations are geocoded once, offline.** `load_fuel_data` reads the price file, keeps US rows,
   keeps the lowest price when an OPIS id appears more than once, and places each station at its
   city's coordinates using a bundled US city list. 6,626 US stations load; 11 stations in 5 small towns
   that the city list lacks use hand-entered coordinates. Canadian rows are skipped because the trip is US-only.
2. **Start and finish are geocoded offline too** when given as `City, ST` or `lat,lng`. Anything
   else falls back to the free Nominatim geocoder (one call, cached).
3. **One OSRM call** (`router.project-osrm.org`, free, no key) returns distance, duration and the
   full route line. Routes are cached for 24 hours in a file cache that all server workers share.
   If that server can't be reached, the same request goes once to the free OSRM mirror at
   `routing.openstreetmap.de`, so a request makes at most two routing calls.
4. **Stations near the route.** Stations sit in an in-memory 0.25° grid. The route is resampled to
   one point per mile, and only stations in nearby grid cells are compared with nearby route
   points, so this takes a few milliseconds even for a 50,000-point route. Each station gets a mile
   marker (where it sits along the route) and its distance from the route.
5. **Cheapest plan.** The classic greedy for the fixed-route gas station problem, which is optimal:
   at each station, if a cheaper one is within one tank, buy just enough to reach it; otherwise, if
   the finish is within one tank, buy just enough to finish; otherwise fill up and go to the
   cheapest station in reach. A randomised test checks it against an exact dynamic program.
6. If a gap is longer than 500 miles with the default corridor, the search widens to 25 and then 50
   miles. This needs no extra API calls.
7. **Every state.** The price file is thin in a few places (California has 8 stations, Rhode Island 2)
   and has none in Alaska, Hawaii or DC. Where listed stations are still more than one tank apart, the
   plan adds a stop marked `"estimated": true`, priced at the average listed price nearby, and explains
   it in `warnings`. So every drivable US trip gets a complete plan. A test plans a trip between every
   pair of the 48 contiguous state capitals plus DC (1,176 trips) and checks every one.

## Assumptions

- The vehicle leaves with a **full tank** (500 miles) and fuels only at stations from the price file.
  `total_fuel_cost` is the money spent at those stops, so a trip under 500 miles costs $0 and
  needs no stop. `fuel_used_for_trip_gallons` shows all the fuel the trip burns.
- Stations are located at their city's centre, because the file gives highway exits, not
  coordinates. Map markers are drawn at the closest point on the route.
- Mile markers use OSRM's road distance. The short drive off the highway to a station is not added.
- Routing uses OSRM's public demo server (car profile). For production, point `OSRM_BASE_URL` at
  your own OSRM instance. The public server has a fair-use limit and no uptime promise.

## Deploying

The repo is ready for [Render](https://render.com) (free plan works) and similar hosts:

- `render.yaml`: in Render choose **New > Blueprint** and pick this repo. It runs `build.sh` (install,
  migrate, load stations), starts `gunicorn`, checks `/health/`, sets `DJANGO_DEBUG=false` and generates
  `DJANGO_SECRET_KEY`. Render's hostname is added to `ALLOWED_HOSTS` automatically.
- `Procfile` and `.python-version` cover hosts that use those instead.
- With `DJANGO_DEBUG=false` the app refuses to start without `DJANGO_SECRET_KEY`, and
  `python manage.py check --deploy` passes.

The station database is rebuilt on every deploy from the files in `data/`, so the server needs no
separate database. The public OSRM server has a fair-use limit, which is fine for a demo; for real
traffic, run your own OSRM and set `OSRM_BASE_URL`.

## Configuration

Environment variables: `DJANGO_SECRET_KEY` (required when `DJANGO_DEBUG` is `false`), `DJANGO_DEBUG`,
`DJANGO_ALLOWED_HOSTS`, `OSRM_BASE_URL`,
`OSRM_FALLBACK_URLS` (comma separated), `FORCE_IPV4` (default true, for hosts without IPv6),
`NOMINATIM_URL`, `GEOCODER_FALLBACK` (`false` to accept only `City, ST` and `lat,lng`),
`HTTP_TIMEOUT_SECONDS`. Vehicle range, mpg and corridor defaults are in `FUEL_ROUTE` in
`config/settings.py`.

## Project layout

```
config/                          Django settings and root URLs
fuelroute/
  models.py                      City, FuelStation
  management/commands/load_fuel_data.py   offline geocoding + loading
  services/geocoding.py          City, ST / lat,lng / Nominatim fallback
  services/routing.py            single OSRM call, cached
  services/stations.py           in-memory grid index, stations along a route
  services/optimizer.py          cheapest fuel plan
  services/trip.py               ties it together, builds the response
  views.py, urls.py, templates/  JSON API, map page and planner page
  tests/                         optimizer, geocoding and API tests (OSRM mocked)
postman/                         Postman collection and OpenAPI file (either imports into Postman)
data/                            price file and US city list
render.yaml, build.sh, Procfile deployment files
```

## Data credits

Route data © OpenStreetMap contributors via OSRM. City coordinates from the
[US Cities Database](https://github.com/kelvins/US-Cities-Database) (MIT).
