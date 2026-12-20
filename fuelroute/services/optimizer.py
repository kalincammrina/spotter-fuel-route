"""Cheapest fuel plan along a fixed route (the classic "gas station problem").

Greedy rule, which is optimal for a single route with a tank of fixed size:

* At a station, look ahead one full tank. If a cheaper station is in reach,
  buy only enough fuel to get to the nearest cheaper one.
* Otherwise, if the destination is in reach, buy only enough to finish.
* Otherwise fill the tank here and drive to the cheapest station in reach.

The vehicle leaves the start with a full tank (it cannot buy at the start
point itself), so from the start it simply drives to the cheapest station
in reach. Fuel is tracked in miles of range to avoid rounding drift.
"""

from dataclasses import dataclass, field

EPS = 1e-9


class UnreachableError(Exception):
    def __init__(self, at_mile, gap_miles):
        self.at_mile, self.gap_miles = at_mile, gap_miles
        super().__init__(
            f"No fuel station within range after mile {at_mile:.1f} "
            f"(next gap is {gap_miles:.1f} miles)"
        )


@dataclass
class Stop:
    candidate: object        # whatever was passed in (e.g. a RouteStation)
    mile: float
    price: float
    gallons: float
    cost: float
    fuel_before_gallons: float


@dataclass
class FuelPlan:
    stops: list = field(default_factory=list)
    total_gallons: float = 0.0
    total_cost: float = 0.0


def plan_fuel_stops(candidates, total_miles, *, range_miles=500.0, mpg=10.0,
                    start_fuel_miles=None, mile=lambda c: c.mile, price=lambda c: c.station["price"]):
    """candidates: iterable sorted by mile. Returns a FuelPlan."""
    cands = [c for c in candidates if EPS < mile(c) < total_miles - EPS]
    miles = [mile(c) for c in cands]
    prices = [price(c) for c in cands]
    n = len(cands)
    fuel = range_miles if start_fuel_miles is None else start_fuel_miles  # miles of range in the tank
    plan = FuelPlan()

    def cheapest_in_reach(start_idx, pos, reach):
        best = None
        for j in range(start_idx, n):
            if miles[j] - pos > reach + EPS:
                break
            if best is None or prices[j] < prices[best] - EPS or (
                abs(prices[j] - prices[best]) <= EPS and miles[j] > miles[best]
            ):
                best = j
        return best

    def next_gap(start_idx, pos):
        nxt = miles[start_idx] if start_idx < n else total_miles
        return nxt - pos

    # Leaving the start point.
    if total_miles <= fuel + EPS:
        return plan
    i = cheapest_in_reach(0, 0.0, fuel)
    if i is None:
        raise UnreachableError(0.0, next_gap(0, 0.0))
    fuel -= miles[i]

    while True:
        pos, p = miles[i], prices[i]
        # 1) Nearest cheaper station within one full tank (and before the destination).
        cheaper = None
        for j in range(i + 1, n):
            if miles[j] - pos > range_miles + EPS:
                break
            if prices[j] < p - EPS:
                cheaper = j
                break
        if cheaper is not None:
            need = miles[cheaper] - pos
        elif total_miles - pos <= range_miles + EPS:
            need = total_miles - pos
        else:
            need = range_miles  # fill up
        buy = max(0.0, need - fuel)
        if buy > EPS:
            gallons = buy / mpg
            plan.stops.append(Stop(cands[i], pos, p, gallons, gallons * p, fuel / mpg))
            plan.total_gallons += gallons
            plan.total_cost += gallons * p
            fuel += buy

        if cheaper is not None:
            nxt = cheaper
        elif total_miles - pos <= range_miles + EPS:
            return plan
        else:
            nxt = cheapest_in_reach(i + 1, pos, range_miles)
            if nxt is None:
                raise UnreachableError(pos, next_gap(i + 1, pos))
        fuel -= miles[nxt] - pos
        i = nxt
