from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.urls import reverse

from .decorators import role_required
from .forms import BootstrapAuthenticationForm, SignUpForm
from .models import User


def home(request):
    if request.user.is_authenticated:
        return redirect("dashboard_redirect")
    return render(request, "accounts/home.html")


def signup(request):
    if request.user.is_authenticated:
        return redirect("dashboard_redirect")
    form = SignUpForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        if user.role == User.Role.TEACHER:
            messages.success(
                request,
                "Your Teacher account request was received. An administrator must verify and activate it before you can sign in.",
            )
            return redirect("login")
        login(request, user)
        messages.success(request, f"Your {user.get_role_display().lower()} account was created.")
        return redirect("dashboard_redirect")
    return render(request, "registration/signup.html", {"form": form})


class AccountLoginView(LoginView):
    authentication_form = BootstrapAuthenticationForm
    template_name = "registration/login.html"
    redirect_authenticated_user = True

    def get_success_url(self):
        return reverse("dashboard_redirect")


@login_required
def dashboard_redirect(request):
    destinations = {
        User.Role.ADMIN: "admin_dashboard",
        User.Role.TEACHER: "teacher_dashboard",
        User.Role.STUDENT: "student_dashboard",
    }
    destination = destinations.get(request.user.effective_role)
    if destination is None:
        raise PermissionDenied
    return redirect(destination)


@role_required(User.Role.ADMIN)
def admin_dashboard(request):
    return render(request, "accounts/dashboard.html", {"dashboard_role": "Admin"})


@role_required(User.Role.TEACHER)
def teacher_dashboard(request):
    return render(request, "accounts/dashboard.html", {"dashboard_role": "Teacher"})


@role_required(User.Role.STUDENT)
def student_dashboard(request):
    return render(request, "accounts/dashboard.html", {"dashboard_role": "Student"})


def permission_denied(request, exception):
    return render(request, "403.html", status=403)


def page_not_found(request, exception):
    return render(request, "404.html", status=404)


def server_error(request):
    return render(request, "500.html", status=500)
