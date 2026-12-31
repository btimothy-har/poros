from django.urls import path

from poros.thinking.api import seats
from poros.trading.api import api

urlpatterns = [path("api/", api.urls), path("seats/", seats.urls)]
