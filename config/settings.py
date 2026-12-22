"""Django settings for the Spotter fuel-route API."""

import os
import tempfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def env_bool(name, default=False):
    return os.environ.get(name, str(default)).lower() in {"1", "true", "yes", "on"}


DEBUG = env_bool("DJANGO_DEBUG", True)
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if not DEBUG:
        from django.core.exceptions import ImproperlyConfigured

        raise ImproperlyConfigured("Set DJANGO_SECRET_KEY when DJANGO_DEBUG is false")
    SECRET_KEY = "django-insecure-dev-only-change-me-for-production"

ALLOWED_HOSTS = [h.strip() for h in os.environ.get(
    "DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,0.0.0.0").split(",") if h.strip()]
# Render (and similar hosts) tell the app its public hostname.
if os.environ.get("RENDER_EXTERNAL_HOSTNAME"):
    ALLOWED_HOSTS.append(os.environ["RENDER_EXTERNAL_HOSTNAME"])

if not DEBUG:
    # The host terminates HTTPS in front of gunicorn; trust its header so links use https.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    # HTTPS redirects and HSTS are left to the host (Render redirects HTTP to HTTPS itself).
    SILENCED_SYSTEM_CHECKS = ["security.W004", "security.W008"]

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "fuelroute",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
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
# do not call the external APIs again. A file cache is shared by all gunicorn
# workers on the machine; set CACHE_DIR to move it.
# Send our origin as the Referer to map tile servers; their usage policies require it
# (Django's default "same-origin" sends none, which gets tiles blocked).
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.filebased.FileBasedCache",
        "LOCATION": os.environ.get("CACHE_DIR", str(Path(tempfile.gettempdir()) / "fuelroute-cache")),
        "TIMEOUT": 60 * 60 * 24,
        "OPTIONS": {"MAX_ENTRIES": 2000},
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
    # Free OSRM mirror (FOSSGIS, OpenStreetMap Germany), used only if the first server fails.
    "OSRM_FALLBACK_URLS": [u for u in os.environ.get(
        "OSRM_FALLBACK_URLS", "https://routing.openstreetmap.de/routed-car").split(",") if u],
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

# Some hosts (Render among them) have no IPv6 route out, and the routing server
# advertises IPv6 too, which fails with "Network is unreachable". Use IPv4.
if env_bool("FORCE_IPV4", True):
    import urllib3.util.connection as _urllib3_conn

    _urllib3_conn.HAS_IPV6 = False

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"fuelroute": {"handlers": ["console"], "level": "INFO"}},
}
