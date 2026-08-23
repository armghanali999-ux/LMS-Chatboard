from django.urls import path

from . import views

app_name = "academics"

urlpatterns = [
    path("upload/", views.upload_dataset, name="upload"),
    path("imports/<int:pk>/", views.batch_detail, name="batch_detail"),
    path("imports/<int:pk>/confirm/", views.confirm_import, name="confirm_import"),
    path("analysis/", views.analysis, name="analysis"),
    path("dashboard/", views.visualization_dashboard, name="dashboard"),
]
