"""Test helpers: a fake OSRM route built from real city coordinates."""

import numpy as np

from fuelroute.models import City
from fuelroute.services.geo import cumulative_miles
from fuelroute.services.routing import Route
from fuelroute.text import normalize_city

# Roughly I-40 / I-44 / I-70 / I-76 from Los Angeles to New York.
LA_TO_NY = [
    ("Los Angeles", "CA"), ("Barstow", "CA"), ("Needles", "CA"), ("Kingman", "AZ"),
    ("Flagstaff", "AZ"), ("Gallup", "NM"), ("Albuquerque", "NM"), ("Tucumcari", "NM"),
    ("Amarillo", "TX"), ("Oklahoma City", "OK"), ("Tulsa", "OK"), ("Joplin", "MO"),
    ("Springfield", "MO"), ("Saint Louis", "MO"), ("Effingham", "IL"), ("Indianapolis", "IN"),
    ("Columbus", "OH"), ("Wheeling", "WV"), ("Pittsburgh", "PA"), ("Harrisburg", "PA"),
    ("Allentown", "PA"), ("New York", "NY"),
]


def city_coords(name, state):
    c = City.objects.filter(state_code=state, name_norm=normalize_city(name)).first()
    assert c is not None, f"{name}, {state} missing from city list"
    return c.latitude, c.longitude


def fake_route(waypoints, step_miles=0.25, road_factor=1.15):
    """Densified polyline through waypoints; distance inflated like a real road."""
    pts = [city_coords(*w) for w in waypoints]
    lats, lngs = [], []
    for (a_lat, a_lng), (b_lat, b_lng) in zip(pts[:-1], pts[1:]):
        seg = float(cumulative_miles(np.array([a_lat, b_lat]), np.array([a_lng, b_lng]))[-1])
        n = max(2, int(seg / step_miles))
        t = np.linspace(0, 1, n, endpoint=False)
        lats.extend(a_lat + (b_lat - a_lat) * t)
        lngs.extend(a_lng + (b_lng - a_lng) * t)
    lats.append(pts[-1][0])
    lngs.append(pts[-1][1])
    miles = float(cumulative_miles(np.array(lats), np.array(lngs))[-1]) * road_factor
    return Route(miles, miles / 60.0, [[lng, lat] for lat, lng in zip(lats, lngs)])
