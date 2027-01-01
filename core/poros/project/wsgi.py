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
