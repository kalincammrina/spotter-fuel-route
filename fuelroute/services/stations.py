"""In-memory spatial index of fuel stations, built once per process.

The ~6,700 US stations are loaded from the database into numpy arrays and
bucketed on a 0.25 degree grid, so finding the stations near a route is a few
milliseconds of numpy work with no database or network access.
"""

import math
import threading
from dataclasses import dataclass

import numpy as np

from .geo import cumulative_miles

CELL_DEG = 0.25
_lock = threading.Lock()
_index = None


@dataclass(frozen=True)
class RouteStation:
    station: dict
    mile: float              # distance from the start, along the route
    off_route_miles: float   # straight-line distance from the route line
    route_point: tuple       # (lat, lng) of the closest point on the route


class StationIndex:
    def __init__(self, stations):
        self.stations = stations
        self.lat = np.array([s["latitude"] for s in stations], dtype=float)
        self.lng = np.array([s["longitude"] for s in stations], dtype=float)
        self.grid = {}
        for i, (la, ln) in enumerate(zip(self.lat, self.lng)):
            self.grid.setdefault(self._cell(la, ln), []).append(i)

    @staticmethod
    def _cell(lat, lng):
        return (math.floor(lat / CELL_DEG), math.floor(lng / CELL_DEG))

    @property
    def mean_price(self):
        return float(np.mean([s["price"] for s in self.stations])) if self.stations else 3.5

    def __len__(self):
        return len(self.stations)

    def along_route(self, lats, lngs, corridor_miles, cum=None, sample_every_miles=1.0):
        """Return stations within corridor_miles of the route, ordered by mile."""
        lats, lngs = np.asarray(lats, float), np.asarray(lngs, float)
        if cum is None:
            cum = cumulative_miles(lats, lngs)
        total = float(cum[-1])
        # Resample the route roughly every mile: long OSRM geometries have tens of
        # thousands of vertices, but one point per mile is plenty for matching.
        targets = np.arange(0.0, total, sample_every_miles)
        idx = np.unique(np.concatenate([np.searchsorted(cum, targets), [len(cum) - 1]]))
        s_lat, s_lng, s_cum = lats[idx], lngs[idx], cum[idx]

        # Bucket the route samples on the same grid as the stations.
        dlat = math.ceil(corridor_miles / (69.0 * CELL_DEG))
        max_abs_lat = min(float(np.max(np.abs(s_lat))), 80.0)
        dlng = math.ceil(corridor_miles / (69.17 * math.cos(math.radians(max_abs_lat)) * CELL_DEG))
        sample_cells = {}
        for k, cell in enumerate(zip(np.floor(s_lat / CELL_DEG).astype(int).tolist(),
                                     np.floor(s_lng / CELL_DEG).astype(int).tolist())):
            sample_cells.setdefault(cell, []).append(k)

        # For every station cell near the route, compare its stations only with the
        # route samples in the surrounding cells.
        station_cells = set()
        for ci, cj in sample_cells:
            for a in range(ci - dlat, ci + dlat + 1):
                for b in range(cj - dlng, cj + dlng + 1):
                    if (a, b) in self.grid:
                        station_cells.add((a, b))

        out = []
        for ci, cj in station_cells:
            near = [k for a in range(ci - dlat, ci + dlat + 1) for b in range(cj - dlng, cj + dlng + 1)
                    for k in sample_cells.get((a, b), ())]
            if not near:
                continue
            near = np.asarray(near)
            cand = np.asarray(self.grid[(ci, cj)])
            c_lat, c_lng = self.lat[cand][:, None], self.lng[cand][:, None]
            n_lat, n_lng = s_lat[near][None, :], s_lng[near][None, :]
            kx = 69.17 * np.cos(np.radians((c_lat + n_lat) / 2))
            d = np.hypot((c_lng - n_lng) * kx, (c_lat - n_lat) * 69.0)
            best = np.argmin(d, axis=1)
            dist = d[np.arange(len(cand)), best]
            for k in np.nonzero(dist <= corridor_miles)[0]:
                j = near[best[k]]
                out.append(RouteStation(
                    station=self.stations[cand[k]],
                    mile=float(s_cum[j]),
                    off_route_miles=float(dist[k]),
                    route_point=(float(s_lat[j]), float(s_lng[j])),
                ))
        out.sort(key=lambda r: (r.mile, r.station["price"]))
        return out


def get_station_index() -> StationIndex:
    global _index
    if _index is None:
        with _lock:
            if _index is None:
                from fuelroute.models import FuelStation

                rows = FuelStation.objects.values(
                    "opis_id", "name", "address", "city", "state",
                    "retail_price", "latitude", "longitude",
                )
                stations = [dict(r, price=float(r["retail_price"])) for r in rows]
                for s in stations:
                    s["retail_price"] = str(s["retail_price"])
                _index = StationIndex(stations)
    return _index


def reset_station_index():
    global _index
    with _lock:
        _index = None
