import random
from types import SimpleNamespace

from django.test import SimpleTestCase

from fuelroute.services.optimizer import UnreachableError, plan_fuel_stops


def st(mile, price):
    return SimpleNamespace(mile=mile, station={"price": price})


def brute_force_cost(stations, total, rng, start_fuel):
    """Exact DP on integer miles: fuel level x station, buying whole miles of fuel."""
    INF = float("inf")
    stations = sorted(stations, key=lambda s: s.mile)
    points = [(0, None)] + [(s.mile, s.station["price"]) for s in stations] + [(total, None)]
    best = {start_fuel: 0.0}  # fuel on arrival at point 0
    for k in range(len(points) - 1):
        mile, price = points[k]
        after = {}
        for fuel, cost in best.items():
            levels = [fuel] if price is None else range(fuel, rng + 1)
            for f2 in levels:
                c = cost + (0 if price is None else (f2 - fuel) * price / 10)
                if c < after.get(f2, INF):
                    after[f2] = c
        gap = points[k + 1][0] - mile
        best = {f - gap: c for f, c in after.items() if f >= gap}
        if not best:
            return None
    return min(best.values())


class OptimizerTests(SimpleTestCase):
    def test_short_trip_needs_no_stop(self):
        plan = plan_fuel_stops([st(100, 3.0)], 450)
        self.assertEqual(plan.stops, [])
        self.assertEqual(plan.total_cost, 0)

    def test_buys_only_enough_to_reach_destination(self):
        plan = plan_fuel_stops([st(400, 3.0)], 700)
        self.assertEqual(len(plan.stops), 1)
        # Arrives at mile 400 with 100 miles left, needs 300 miles -> 20 gallons.
        self.assertAlmostEqual(plan.stops[0].gallons, 20.0)
        self.assertAlmostEqual(plan.total_cost, 60.0)

    def test_prefers_cheaper_station_in_reach(self):
        plan = plan_fuel_stops([st(300, 4.0), st(450, 3.0), st(800, 3.5)], 1200)
        self.assertEqual([s.mile for s in plan.stops], [450, 800])
        self.assertAlmostEqual(plan.stops[0].gallons, 45.0)  # fill at the cheap one
        self.assertAlmostEqual(plan.stops[1].gallons, 25.0)  # arrives with 150 mi, needs 400

    def test_unreachable_gap(self):
        with self.assertRaises(UnreachableError):
            plan_fuel_stops([st(200, 3.0), st(800, 3.0)], 1000)

    def test_never_runs_dry_and_matches_exact_dp(self):
        rnd = random.Random(7)
        for _ in range(300):
            total = rnd.randint(30, 120)
            n = rnd.randint(1, 12)
            stations = [st(rnd.randint(1, total - 1), round(rnd.uniform(2.5, 4.5), 2)) for _ in range(n)]
            stations.sort(key=lambda s: s.mile)
            rng, start = 25, 25
            expected = brute_force_cost(stations, total, rng, start)
            try:
                plan = plan_fuel_stops(stations, total, range_miles=rng)
            except UnreachableError:
                self.assertIsNone(expected)
                continue
            self.assertIsNotNone(expected)
            self.assertAlmostEqual(plan.total_cost, expected, places=6)
            # Fuel never goes negative between stops.
            fuel, pos = start, 0
            for s in plan.stops:
                fuel -= s.mile - pos
                self.assertGreaterEqual(fuel, -1e-6)
                fuel += s.gallons * 10
                self.assertLessEqual(fuel, rng + 1e-6)
                pos = s.mile
            self.assertGreaterEqual(fuel - (total - pos), -1e-6)
