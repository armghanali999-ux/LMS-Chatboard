from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, render

from academics.access import authorized_students
from academics.services import visualization_analytics
from accounts.decorators import role_required
from accounts.models import User
from predictions.models import ModelTrainingRun
from predictions.services import PredictionServiceError, prediction_chart_image, predictions_for_user

from .services import filter_prediction_rows, report_filter_context, student_summary_rows


@login_required
def report_index(request):
    allowed = authorized_students(request.user)
    return render(
        request,
        "reports/index.html",
        {
            "own_profile": allowed.first() if request.user.effective_role == User.Role.STUDENT else None,
            "student_options": allowed.order_by("student_id") if request.user.effective_role != User.Role.STUDENT else None,
            "is_staff_reporter": request.user.effective_role in (User.Role.ADMIN, User.Role.TEACHER),
        },
    )


@login_required
def student_report(request, pk):
    student = get_object_or_404(authorized_students(request.user), pk=pk)
    filters = report_filter_context(request.user, request.GET, student=student, allow_scope_filters=False)
    analytics = visualization_analytics(list(filters["records"]))
    prediction_error = ""
    prediction_rows = []
    model_run = None
    try:
        model_run, prediction_rows = predictions_for_user(request.user, student.student_id)
        prediction_rows = filter_prediction_rows(prediction_rows, filters["selected"])
    except PredictionServiceError as exc:
        prediction_error = exc.user_message
    return render(
        request,
        "reports/student_report.html",
        {
            **filters,
            **analytics,
            "student": student,
            "model_run": model_run,
            "prediction_rows": prediction_rows,
            "prediction_error": prediction_error,
            "prediction_chart": prediction_chart_image(prediction_rows),
        },
    )


@role_required(User.Role.ADMIN, User.Role.TEACHER)
def class_report(request):
    filters = report_filter_context(request.user, request.GET)
    analytics = visualization_analytics(list(filters["records"]))
    return render(
        request,
        "reports/class_report.html",
        {**filters, **analytics, "student_summaries": student_summary_rows(analytics["rows"])},
    )


@login_required
def prediction_report(request):
    if request.user.effective_role not in (User.Role.ADMIN, User.Role.TEACHER, User.Role.STUDENT):
        raise PermissionDenied
    filters = report_filter_context(request.user, request.GET)
    selected_student = filters["selected"]["student"] if request.user.effective_role != User.Role.STUDENT else ""
    prediction_error = ""
    predictions = []
    model_run = ModelTrainingRun.objects.first()
    try:
        model_run, predictions = predictions_for_user(request.user, selected_student)
        predictions = filter_prediction_rows(predictions, filters["selected"])
    except PredictionServiceError as exc:
        prediction_error = exc.user_message
    return render(
        request,
        "reports/prediction_report.html",
        {
            **filters,
            "predictions": predictions,
            "model_run": model_run,
            "prediction_error": prediction_error,
            "prediction_chart": prediction_chart_image(predictions),
            "show_scope_filters": request.user.effective_role != User.Role.STUDENT,
        },
    )
