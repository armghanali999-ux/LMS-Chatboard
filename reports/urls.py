from django.urls import path

from . import views

app_name = "reports"

urlpatterns = [
    path("", views.report_index, name="index"),
    path("students/<int:pk>/", views.student_report, name="student"),
    path("class/", views.class_report, name="class"),
    path("predictions/", views.prediction_report, name="predictions"),
]
