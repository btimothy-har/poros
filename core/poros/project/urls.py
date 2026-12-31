from django.urls import path

from poros.trading.api import api

urlpatterns = [path("api/", api.urls)]
