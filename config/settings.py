"""Django settings for the Spotter fuel-route API."""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def env_bool(name, default=False):
    return os.environ.get(name, str(default)).lower() in {"1", "true", "yes", "on"}


SECRET_KEY = os.environ.get(
    "DJANGO_SECRET_KEY", "django-insecure-dev-only-change-me-for-production"
)
DEBUG = env_bool("DJANGO_DEBUG", True)
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,0.0.0.0").split(",")

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "fuelroute",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": ["django.template.context_processors.request"]},
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

# Routes and geocoding results are cached so repeat requests (and the map page)
# do not call the external APIs again.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "fuelroute",
        "TIMEOUT": 60 * 60 * 24,
    }
}

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = False
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Fuel route settings -------------------------------------------------
FUEL_ROUTE = {
    # Free, keyless OSRM routing server (OpenStreetMap data).
    "OSRM_BASE_URL": os.environ.get("OSRM_BASE_URL", "https://router.project-osrm.org"),
    # Free, keyless Nominatim geocoder, only used when a location is not
    # "City, ST" or "lat,lng" (those are resolved offline).
    "NOMINATIM_URL": os.environ.get(
        "NOMINATIM_URL", "https://nominatim.openstreetmap.org/search"
    ),
    "GEOCODER_FALLBACK": env_bool("GEOCODER_FALLBACK", True),
    "HTTP_USER_AGENT": os.environ.get("HTTP_USER_AGENT", "spotter-fuel-route-api/1.0"),
    "HTTP_TIMEOUT_SECONDS": float(os.environ.get("HTTP_TIMEOUT_SECONDS", "15")),
    "VEHICLE_RANGE_MILES": 500.0,
    "VEHICLE_MPG": 10.0,
    # Stations are geocoded to their city, so we look for stations within this
    # many miles of the route line. Widened automatically if a gap is too big.
    "DEFAULT_CORRIDOR_MILES": 10.0,
    "CORRIDOR_FALLBACKS_MILES": [25.0, 50.0],
    "MAX_CORRIDOR_MILES": 50.0,
    "MAX_GEOMETRY_POINTS": 1500,
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"fuelroute": {"handlers": ["console"], "level": "INFO"}},
}
