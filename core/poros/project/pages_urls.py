from django.contrib.auth.views import LoginView
from django.urls import path

from poros.thinking.pages import views

urlpatterns = [
    path("", views.seats, name="seats"),
    path("theses/", views.theses, name="theses"),
    path("theses/<int:number>/", views.thesis, name="thesis"),
    path("waiting/", views.waiting, name="waiting"),
    path("turns/<int:number>/", views.turn, name="turn"),
    path("login/", LoginView.as_view(template_name="pages/login.html"), name="login"),
    path("style.css", views.style, name="style"),
]
