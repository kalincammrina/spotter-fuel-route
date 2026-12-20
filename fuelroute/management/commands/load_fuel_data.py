"""Load US cities and fuel stations, geocoding every station offline.

Run once after `migrate`. Request handling then never geocodes stations,
which keeps the API fast and limits external calls to the routing API.
"""

import csv
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from fuelroute.models import City, FuelStation
from fuelroute.services.stations import reset_station_index
from fuelroute.text import US_STATE_CODES, normalize_city

DATA_DIR = Path(settings.BASE_DIR) / "data"

# A handful of towns in the price file that are missing from the city list.
MANUAL_CITY_COORDS = {
    ("GA", "PORT WENTWORTH"): (32.1488, -81.1632),
    ("NJ", "ELIZABETHPORT"): (40.6487, -74.1857),
    ("AL", "EVERGREEN"): (31.4335, -86.9569),
    ("VA", "HENRICO"): (37.5530, -77.4600),
    ("IL", "UNIVERSITY PARK"): (41.4459, -87.6834),
}


class Command(BaseCommand):
    help = "Load US cities and the fuel price file, geocoding stations to city centroids."

    def add_arguments(self, parser):
        parser.add_argument("--prices", default=str(DATA_DIR / "fuel-prices-for-be-assessment.csv"))
        parser.add_argument("--cities", default=str(DATA_DIR / "us_cities.csv"))

    @transaction.atomic
    def handle(self, *args, **opts):
        cities = self._load_cities(opts["cities"])
        self.stdout.write(f"Loaded {City.objects.count()} US cities")
        self._load_stations(opts["prices"], cities)
        reset_station_index()

    def _load_cities(self, path):
        City.objects.all().delete()
        lookup, rows = {}, []
        with open(path, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                norm = normalize_city(r["city"])
                lat, lng = float(r["latitude"]), float(r["longitude"])
                rows.append(City(state_code=r["state_code"], state_name=r["state_name"],
                                 name=r["city"], name_norm=norm, latitude=lat, longitude=lng))
                lookup.setdefault((r["state_code"], norm), (lat, lng))
                lookup.setdefault((r["state_code"], norm.replace(" ", "")), (lat, lng))
        City.objects.bulk_create(rows, batch_size=2000)
        return lookup

    def _load_stations(self, path, cities):
        FuelStation.objects.all().delete()
        best = {}  # OPIS id -> row with the lowest price (the file repeats some ids)
        skipped_non_us = unmatched = 0
        with open(path, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                state = r["State"].strip().upper()
                if state not in US_STATE_CODES:
                    skipped_non_us += 1
                    continue
                opis_id = int(r["OPIS Truckstop ID"])
                price = Decimal(r["Retail Price"].strip())
                if opis_id not in best or price < best[opis_id][1]:
                    best[opis_id] = (r, price)

        stations = []
        manual = 0
        for opis_id, (r, price) in best.items():
            state, norm = r["State"].strip().upper(), normalize_city(r["City"])
            coords = cities.get((state, norm)) or cities.get((state, norm.replace(" ", "")))
            source = "city"
            if coords is None and (state, norm) in MANUAL_CITY_COORDS:
                coords, source = MANUAL_CITY_COORDS[(state, norm)], "manual"
                manual += 1
            if coords is None:
                unmatched += 1
                self.stderr.write(f"No coordinates for {r['City']}, {state} (id {opis_id})")
                continue
            rack = r.get("Rack ID", "").strip()
            stations.append(FuelStation(
                opis_id=opis_id, name=r["Truckstop Name"].strip(), address=r["Address"].strip(),
                city=r["City"].strip(), state=state, rack_id=int(rack) if rack.isdigit() else None,
                retail_price=price, latitude=coords[0], longitude=coords[1], geocode_source=source,
            ))
        FuelStation.objects.bulk_create(stations, batch_size=2000)
        self.stdout.write(self.style.SUCCESS(
            f"Loaded {len(stations)} US stations ({manual} placed by hand); "
            f"skipped {skipped_non_us} non-US rows, {unmatched} unmatched"
        ))
