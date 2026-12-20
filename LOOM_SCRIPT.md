# Loom script (about 4.5 minutes)

Before recording: `python manage.py runserver`, import `postman/spotter-fuel-route.postman_collection.json`,
and run request 1 once so you know OSRM answers. Then restart the server so the demo starts with an
empty cache.

## 0:00 to 0:20, intro

"Hi, I'm Kalin. This is my Django API for the fuel route assessment. You give it a start and a finish
in the USA, and it returns the route, the cheapest places to fuel up for a truck with a 500 mile range,
and the total fuel cost at 10 miles per gallon."

## 0:20 to 1:40, Postman demo

1. **Request 1, Los Angeles to New York.** Send it. Point at:
   - `route.distance_miles` and `duration_hours`.
   - `fuel_stops`: each stop's price, mile marker, gallons bought and cost. "No leg is longer than
     500 miles, and it sometimes buys only a few gallons because a cheaper station is just ahead."
   - `fuel_summary.total_fuel_cost`.
   - `meta.external_api_calls` is 1, and `timing_ms`: "almost all of the time is the one routing
     call. The fuel planning itself is around 15 milliseconds."
2. **Request 4, the same trip again.** "Zero external calls, it comes from the cache, a few milliseconds."
3. **Request 6, the map.** Open Preview, or paste `map_url` in the browser. Show the route, the stop
   markers and the summary panel.
4. **Request 2, Chicago to Houston as a POST.** "POST takes a form body or raw JSON, whichever the client sends."
5. **Request 7 or 8.** "Bad input gets a clear 400."
6. Optional: open `http://127.0.0.1:8000/` in the browser. "There's also a small planner page on top of
   the same API, for people who aren't using Postman."

## 1:40 to 4:00, code overview

1. `fuelroute/management/commands/load_fuel_data.py`: "The price file has no coordinates, and
   geocoding 6,600 stations per request would be slow and would call an API thousands of times. So I
   geocode once, offline, by matching each station's city against a free US city list. Duplicate
   station ids keep the lowest price, and Canadian rows are skipped."
2. `services/geocoding.py`: "Start and finish in `City, ST` or `lat,lng` form also resolve offline.
   Only free-text addresses fall back to Nominatim."
3. `services/routing.py`: "One call to OSRM, a free routing API on OpenStreetMap data with no key.
   It gives distance, duration and the full route line, and I cache it."
4. `services/stations.py`: "Stations live in memory on a quarter-degree grid. I sample the route
   every mile and only compare stations with route points in nearby cells. That gives each station a
   mile marker along the route."
5. `services/optimizer.py`: "This is the cheapest-fuel greedy. At each station: if something
   cheaper is within one tank, buy just enough to get there. If the finish is in reach, buy just
   enough to finish. Otherwise fill up and go to the cheapest station in reach. This is optimal for a
   fixed route, and my tests check it against an exact dynamic program on random cases."
6. `services/trip.py` and `views.py`: "This ties it together and shapes the JSON. Same endpoint for
   GET and POST (form or JSON body), and the map view reuses the cached route."

## 4:00 to 4:30, wrap up

"Assumptions: the truck starts with a full tank, stations are placed at their city centre, and the
search corridor widens automatically if there's a gap. There are 23 tests, including one that plans a trip between every pair of state capitals, with OSRM mocked. Thanks
for watching."
