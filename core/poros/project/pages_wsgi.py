"""What the pages' server runs: `gunicorn poros.project.pages_wsgi`."""

import os

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.wsgi import get_wsgi_application

SHORTEST_KEY = 50

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "poros.project.pages_settings")
application = get_wsgi_application()
if len(settings.SECRET_KEY) < SHORTEST_KEY:
    raise ImproperlyConfigured(f"POROS_PAGES_SECRET_KEY needs {SHORTEST_KEY} characters or more")
