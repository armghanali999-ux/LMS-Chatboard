from django.urls import path

from . import views

app_name = "predictions"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("train/", views.train, name="train"),
]
