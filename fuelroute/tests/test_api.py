import time
from unittest import mock

from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings

from fuelroute.services import routing
from fuelroute.services.geocoding import geocode
from fuelroute.services.stations import get_station_index, reset_station_index

from .helpers import LA_TO_NY, fake_route


class DataTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("load_fuel_data", stdout=open("/dev/null", "w"))

    def setUp(self):
        cache.clear()
        reset_station_index()


class GeocodingTests(DataTestCase):
    def test_city_state_formats(self):
        for q in ["St. Louis, MO", "Saint Louis, Missouri", "saint louis mo", "St Louis, MO, USA"]:
            loc = geocode(q)
            self.assertEqual(loc.source, "city_db", q)
            self.assertAlmostEqual(loc.lat, 38.63, delta=0.2)

    def test_coordinates(self):
        loc = geocode("41.8781, -87.6298")
        self.assertEqual(loc.source, "coordinates")

    def test_outside_usa_rejected(self):
        with self.assertRaises(Exception):
            geocode("51.5072, -0.1276")  # London

    @override_settings(FUEL_ROUTE={**__import__("django.conf").conf.settings.FUEL_ROUTE,
                                   "GEOCODER_FALLBACK": False})
    def test_unknown_without_fallback(self):
        with self.assertRaises(Exception):
            geocode("Nowhereville, ZZ")

    def test_station_index_loaded(self):
        self.assertGreater(len(get_station_index()), 6000)


class RouteApiTests(DataTestCase):
    def mock_osrm(self, route):
        return mock.patch.object(routing, "fetch_osrm_route", return_value=route)

    def test_cross_country_plan(self):
        route = fake_route(LA_TO_NY)
        with self.mock_osrm(route) as m:
            resp = self.client.get("/api/route/", {"start": "Los Angeles, CA", "finish": "New York, NY"})
        self.assertEqual(resp.status_code, 200, resp.content)
        data = resp.json()
        self.assertEqual(m.call_count, 1)
        self.assertEqual(data["meta"]["external_api_calls"], 1)
        stops = data["fuel_stops"]
        self.assertGreaterEqual(len(stops), 5)
        # No leg longer than the 500 mile range.
        marks = [0] + [s["mile_marker"] for s in stops] + [data["route"]["distance_miles"]]
        self.assertTrue(all(b - a <= 500.5 for a, b in zip(marks, marks[1:])), marks)
        # Total equals the sum of the stops and gallons line up with 10 mpg.
        self.assertAlmostEqual(sum(s["cost"] for s in stops), data["fuel_summary"]["total_fuel_cost"], delta=0.05)
        bought = data["fuel_summary"]["total_gallons_purchased"]
        self.assertAlmostEqual(bought, (route.distance_miles - 500) / 10, delta=0.5)
        self.assertIn("geometry", data["route"])
        self.assertIn("/api/route/map/", data["map_url"])

    def test_post_json_and_cache(self):
        route = fake_route(LA_TO_NY[:9])  # LA to Amarillo
        body = {"start": "Los Angeles, CA", "finish": "Amarillo, TX", "include_geometry": False}
        with self.mock_osrm(route) as m:
            first = self.client.post("/api/route/", body, content_type="application/json").json()
            second = self.client.post("/api/route/", body, content_type="application/json").json()
            page = self.client.get("/api/route/map/", {"start": "Los Angeles, CA", "finish": "Amarillo, TX"})
        self.assertEqual(m.call_count, 1)
        self.assertEqual(second["meta"]["external_api_calls"], 0)
        self.assertTrue(second["meta"]["route_from_cache"])
        self.assertEqual(first["fuel_summary"], second["fuel_summary"])
        self.assertNotIn("geometry", first["route"])
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "leaflet")

    def test_short_trip_has_no_stops(self):
        route = fake_route([("Chicago", "IL"), ("Saint Louis", "MO")])
        with self.mock_osrm(route):
            data = self.client.get("/api/route/", {"start": "Chicago, IL", "finish": "St. Louis, MO"}).json()
        self.assertEqual(data["fuel_stops"], [])
        self.assertEqual(data["fuel_summary"]["total_fuel_cost"], 0)

    def test_validation_errors(self):
        self.assertEqual(self.client.get("/api/route/").status_code, 400)
        self.assertEqual(self.client.get("/api/route/", {"start": "Chicago, IL", "finish": "Toronto, ON",
                                                          "corridor_miles": "abc"}).status_code, 400)
        r = self.client.post("/api/route/", "not json", content_type="application/json")
        self.assertEqual(r.status_code, 400)
        r = self.client.get("/api/route/", {"start": "48.85,2.35", "finish": "Chicago, IL"})
        self.assertEqual(r.status_code, 400)

    def test_routing_failure_is_502(self):
        with mock.patch.object(routing, "fetch_osrm_route", side_effect=routing.RoutingError("down")):
            r = self.client.get("/api/route/", {"start": "Chicago, IL", "finish": "Denver, CO"})
        self.assertEqual(r.status_code, 502)

    def test_planning_is_fast(self):
        route = fake_route(LA_TO_NY, step_miles=0.05)  # ~60k vertices, like a full OSRM geometry
        with self.mock_osrm(route):
            self.client.get("/api/route/", {"start": "Los Angeles, CA", "finish": "New York, NY"})  # warm up
            cache.clear()
            t = time.perf_counter()
            data = self.client.get("/api/route/", {"start": "Los Angeles, CA", "finish": "New York, NY"}).json()
            elapsed = time.perf_counter() - t
        self.assertLess(elapsed, 1.0, data["meta"])


class NominatimFallbackTests(DataTestCase):
    def test_free_text_address_uses_one_geocoding_call(self):
        fake = mock.Mock()
        fake.json.return_value = [{"lat": "39.7392", "lon": "-104.9903", "display_name": "Denver, Colorado"}]
        fake.raise_for_status.return_value = None
        with mock.patch("fuelroute.services.geocoding.requests.get", return_value=fake) as g:
            loc = geocode("1437 Bannock St, Denver")
            again = geocode("1437 Bannock St, Denver")
        self.assertEqual(g.call_count, 1)  # second lookup is cached
        self.assertEqual(loc.source, "nominatim")
        self.assertEqual(again.lat, loc.lat)


class PostBodyFormatTests(DataTestCase):
    """Postman can send a body as raw JSON (any Content-Type), form-data or urlencoded."""

    def setUp(self):
        super().setUp()
        self.route = fake_route([("Dallas", "TX"), ("Waco", "TX"), ("Austin", "TX")])

    def post(self, *args, **kwargs):
        with mock.patch.object(routing, "fetch_osrm_route", return_value=self.route):
            return self.client.post(*args, **kwargs)

    def test_formats(self):
        body = {"start": "Dallas, TX", "finish": "Austin, TX"}
        cases = {
            "json": self.post("/api/route/", body, content_type="application/json"),
            "json-as-text": self.post("/api/route/", '{"start": "Dallas, TX", "finish": "Austin, TX"}',
                                      content_type="text/plain"),
            "json-charset": self.post("/api/route/", body, content_type="application/json; charset=utf-8"),
            "form-data": self.post("/api/route/", body),
            "urlencoded": self.post("/api/route/", "start=Dallas%2C+TX&finish=Austin%2C+TX",
                                    content_type="application/x-www-form-urlencoded"),
            "query-only": self.post("/api/route/?start=Dallas,%20TX&finish=Austin,%20TX"),
        }
        for name, resp in cases.items():
            self.assertEqual(resp.status_code, 200, (name, resp.content[:200]))
            self.assertEqual(resp.json()["finish"]["label"], "Austin, TX", name)

    def test_bad_json_message(self):
        r = self.post("/api/route/", "{start: Dallas}", content_type="application/json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("form fields", r.json()["error"])
