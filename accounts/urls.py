from django.contrib.auth.views import LogoutView
from django.urls import path

from .views import (
    AccountLoginView,
    admin_dashboard,
    dashboard_redirect,
    home,
    signup,
    student_dashboard,
    teacher_dashboard,
)

urlpatterns = [
    path("", home, name="home"),
    path("login/", AccountLoginView.as_view(), name="login"),
    path("signup/", signup, name="signup"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("dashboard/", dashboard_redirect, name="dashboard_redirect"),
    path("dashboard/admin/", admin_dashboard, name="admin_dashboard"),
    path("dashboard/teacher/", teacher_dashboard, name="teacher_dashboard"),
    path("dashboard/student/", student_dashboard, name="student_dashboard"),
]
