"""What the API's server runs: `gunicorn poros.project.wsgi`."""

import os

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.wsgi import get_wsgi_application

SHORTEST_TOKEN = 32

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "poros.project.settings")
application = get_wsgi_application()
if len(settings.API_TOKEN) < SHORTEST_TOKEN:
    raise ImproperlyConfigured(f"POROS_API_TOKEN needs {SHORTEST_TOKEN} characters or more")
# The agent's may be missing, and then its part of the API lets nobody in.
if settings.SANDBOX_API_TOKEN and (
    len(settings.SANDBOX_API_TOKEN) < SHORTEST_TOKEN
    or settings.SANDBOX_API_TOKEN == settings.API_TOKEN
):
    raise ImproperlyConfigured(
        f"POROS_SANDBOX_API_TOKEN needs {SHORTEST_TOKEN} characters or more, and not the engine's"
    )
