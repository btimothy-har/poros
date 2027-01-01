"""Django settings, read from the environment.

`.env.example` lists every variable. The defaults are the local stores that `make stores` starts.
"""

import hashlib
import os
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import SplitResult, unquote, urlsplit

# The repository's root, not `core/`: the default archive is there.
BASE_DIR = Path(__file__).resolve().parents[3]


def _store_url(variable: str, default: str, schemes: set[str]) -> SplitResult:
    """Parse a store's URL. Errors name the variable and never its value, which holds a password."""
    url = urlsplit(os.environ.get(variable) or default)
    if url.scheme not in schemes:
        raise ValueError(f"{variable} must start with one of: {', '.join(sorted(schemes))}")
    if not (url.hostname and url.username and url.path.strip("/")):
        raise ValueError(f"{variable} must name a user, a host and a database")
    # libpq reads a query's `host` or `hostaddr` in place of the host that the tests check.
    if url.query or url.fragment:
        raise ValueError(f"{variable} must have no query or fragment")
    return url


# Working copies share one Postgres and one ClickHouse, so each has test databases of its own.
TEST_DATABASE = f"test_poros_{hashlib.sha256(str(BASE_DIR).encode()).hexdigest()[:12]}"

_postgres = _store_url(
    "POROS_DATABASE_URL",
    "postgresql://poros:poros@127.0.0.1:15432/poros",
    {"postgres", "postgresql"},
)
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": _postgres.hostname,
        "PORT": _postgres.port or 5432,
        "USER": unquote(_postgres.username or ""),
        "PASSWORD": unquote(_postgres.password or ""),
        "NAME": unquote(_postgres.path.strip("/")),
        "TEST": {"NAME": TEST_DATABASE},
    }
}

# ClickHouse never goes through the ORM. These are `clickhouse_connect.get_client`'s arguments.
_clickhouse = _store_url(
    "POROS_CLICKHOUSE_URL",
    "http://poros:poros@127.0.0.1:18123/poros",
    {"http", "https"},
)
CLICKHOUSE: dict[str, Any] = {
    "interface": _clickhouse.scheme,
    "host": _clickhouse.hostname,
    "port": _clickhouse.port or (8443 if _clickhouse.scheme == "https" else 8123),
    "username": unquote(_clickhouse.username or ""),
    "password": unquote(_clickhouse.password or ""),
    "database": unquote(_clickhouse.path.strip("/")),
}

# Every provider response, unchanged. A relative path starts at the repository's root.
ARCHIVE_DIR = BASE_DIR / (os.environ.get("POROS_ARCHIVE_DIR") or "var/archive")

EODHD_API_KEY = os.environ.get("EODHD_API_KEY", "")
# The key goes to this address. Only a stand-in for EODHD needs another one.
EODHD_BASE_URL = os.environ.get("EODHD_BASE_URL") or "https://eodhd.com/api"

# The call units that the seats' lookups may use in a day. A text here, so that a wrong one stops
# the lookups that need a request and nothing else of the API.
LOOKUP_UNITS_A_DAY = os.environ.get("POROS_LOOKUP_UNITS_A_DAY", "")

# `poros capture --missing`: the first day it fetches, and how many requests one run may make.
CAPTURE_START = date.fromisoformat(os.environ.get("POROS_CAPTURE_START") or "2005-01-03")
_max_requests = os.environ.get("POROS_CAPTURE_MAX_REQUESTS")
CAPTURE_MAX_REQUESTS = int(_max_requests) if _max_requests else None
if CAPTURE_MAX_REQUESTS is not None and CAPTURE_MAX_REQUESTS < 0:
    raise ValueError("POROS_CAPTURE_MAX_REQUESTS must not be negative")

# Pydantic Logfire. Without a token nothing is sent. The alerts look only at `prod`.
LOGFIRE_TOKEN = os.environ.get("LOGFIRE_TOKEN", "")
LOGFIRE_ENVIRONMENT = os.environ.get("LOGFIRE_ENVIRONMENT") or "dev"

# ClickHouse's client works through urllib3, whose warnings hold the address that did not answer.
# The client sets the level of `urllib3` itself, so this names the logger below it.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "loggers": {"urllib3.connectionpool": {"level": "ERROR"}},
}

# `django.contrib.postgres` has the constraints of the register of security IDs.
# `auth`, `contenttypes` and `sessions` are the pages' login (pages_settings.py). They are here so
# that `migrate` makes their tables and `createsuperuser` works. Django's admin is not installed.
INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.postgres",
    "poros.warehouse",
    "poros.trading",
    "poros.thinking",
]

# The API that the engine calls. `api` is its container's name in compose.yml.
ROOT_URLCONF = "poros.project.urls"
ALLOWED_HOSTS = ["api", "localhost", "127.0.0.1"]
# What the engine proves itself with. Without one the API's server does not start.
API_TOKEN = os.environ.get("POROS_API_TOKEN", "")

# The waker, which gives the agent its turns. It takes none unless this is `on`, nor without all
# three caps. They are texts here, so that a wrong one stops the waker and nothing else.
WAKER = os.environ.get("POROS_WAKER", "")
WAKER_CAPS = {
    name: os.environ.get(name, "")
    for name in ("POROS_WAKER_TURNS_A_DAY", "POROS_WAKER_TURN_SECONDS", "POROS_WAKER_TURN_STEPS")
}
# The folder with one YAML file for each seat: the repository's own, unless another is named.
SEATS_DIR = str(BASE_DIR / (os.environ.get("POROS_SEATS_DIR") or "seats"))
# The login of the agent's program. Beside it the sandbox has one secret more, the pass of its turn.
SANDBOX_LOGIN = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN", "")
# With `on` the gate has the login in place of the sandbox, which then has the pass alone.
GATE_HOLDS_LOGIN = os.environ.get("POROS_GATE_HOLDS_LOGIN", "") == "on"
SANDBOX_IMAGE = os.environ.get("POROS_SANDBOX_IMAGE") or "localhost/poros-sandbox:dev"
# A folder of the machine that podman runs on. Then, as the waker's container has them, the seats'
# own folders, which are in it, and podman's socket.
ROOT = os.environ.get("POROS_ROOT", "")
SEAT_FOLDERS = "/thinking/seats"
PODMAN_SOCKET = "/run/podman/podman.sock"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
TIME_ZONE = "UTC"
USE_TZ = True
