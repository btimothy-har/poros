"""The settings of the pages' service: Poros's own, with the pages in place of the API and a login.

The service is given the database's address and its own signing key, and no other secret.
"""

import os
from urllib.parse import urlsplit

from django.utils.csp import CSP

from poros.project.settings import *  # noqa: F403

# Signs the login's form and the session. pages_wsgi.py refuses to start with a short one.
SECRET_KEY = os.environ.get("POROS_PAGES_SECRET_KEY", "")
DEBUG = False
ROOT_URLCONF = "poros.project.pages_urls"
# The port is published on the machine's loopback address, and nowhere else.
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
CSRF_TRUSTED_ORIGINS: list[str] = []
# Something in front of the port can serve it under another name, and end TLS there. Pages then
# get that host, and an https `Origin`, over plain HTTP. This is the address as a browser has it.
if _origin := os.environ.get("POROS_PAGES_ORIGIN", "").lower():
    _parts = urlsplit(_origin)
    if not _parts.hostname or _origin != f"https://{_parts.netloc}" or "@" in _parts.netloc:
        raise ValueError("POROS_PAGES_ORIGIN must be as https://name or https://name:port")
    ALLOWED_HOSTS = [*ALLOWED_HOSTS, _parts.hostname]
    CSRF_TRUSTED_ORIGINS = [_origin]

MIDDLEWARE = [
    "poros.thinking.pages.middleware.guard",
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    # Every view needs a login, but for those that say they do not.
    "django.contrib.auth.middleware.LoginRequiredMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates", "APP_DIRS": True}]
# Nothing of another host, and no script at all.
SECURE_CSP = {
    "default-src": [CSP.NONE],
    "style-src": [CSP.SELF],
    "form-action": [CSP.SELF],
    "base-uri": [CSP.NONE],
    "frame-ancestors": [CSP.NONE],
}

LOGIN_URL = "/login/"
LOGIN_REDIRECT_URL = "/"
# Cookies are shared by the ports of a host, and Airflow's screen is on another one.
SESSION_COOKIE_NAME = "poros_pages_session"
CSRF_COOKIE_NAME = "poros_pages_csrf"
# There is no way to log out, so a login does not last long.
SESSION_COOKIE_AGE = 7 * 24 * 60 * 60
