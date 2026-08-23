from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render

from academics.access import authorized_students
from accounts.decorators import role_required
from accounts.models import User

from .models import ModelTrainingRun
from .services import PredictionServiceError, predictions_for_user, train_models


@login_required
def dashboard(request):
    if request.user.effective_role not in (User.Role.ADMIN, User.Role.TEACHER, User.Role.STUDENT):
        raise PermissionDenied
    selected_student = request.GET.get("student", "").strip()
    if request.user.effective_role == User.Role.STUDENT:
        selected_student = ""
    latest = ModelTrainingRun.objects.first()
    prediction_error = ""
    predictions = []
    try:
        loaded_run, predictions = predictions_for_user(request.user, selected_student)
        latest = loaded_run
    except PredictionServiceError as exc:
        prediction_error = exc.user_message

    classification_display = None
    if latest and request.user.effective_role in (User.Role.ADMIN, User.Role.TEACHER):
        classification_display = {
            key: round(float(latest.classification_metrics.get(key, 0)) * 100, 2)
            for key in ("accuracy", "precision", "recall", "f1", "roc_auc")
        }
        matrix = latest.classification_metrics.get("confusion_matrix", [[0, 0], [0, 0]])
        classification_display.update(
            {
                "true_fail": matrix[0][0],
                "false_pass": matrix[0][1],
                "false_fail": matrix[1][0],
                "true_pass": matrix[1][1],
            }
        )
    return render(
        request,
        "predictions/dashboard.html",
        {
            "latest": latest,
            "predictions": predictions,
            "prediction_error": prediction_error,
            "classification_display": classification_display,
            "show_metrics": request.user.effective_role in (User.Role.ADMIN, User.Role.TEACHER),
            "can_train": request.user.effective_role == User.Role.ADMIN,
            "student_options": authorized_students(request.user).order_by("student_id")
            if request.user.effective_role != User.Role.STUDENT else None,
            "selected_student": selected_student,
        },
    )


@role_required(User.Role.ADMIN)
def train(request):
    if request.method != "POST":
        raise PermissionDenied
    try:
        run = train_models(request.user)
    except PredictionServiceError as exc:
        messages.error(request, str(exc) or exc.user_message)
    else:
        messages.success(request, f"Model {run.version} trained and saved successfully.")
    return redirect("predictions:dashboard")
