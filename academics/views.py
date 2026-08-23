from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render

from accounts.decorators import role_required
from accounts.models import User
from .access import authorized_students
from .forms import CSVUploadForm
from .models import AcademicRecord, ImportBatch, ImportIssue, Subject
from .services import (
    CSVValidationError,
    import_batch,
    performance_statistics,
    validate_csv,
    visualization_analytics,
)


staff_access = role_required(User.Role.ADMIN, User.Role.TEACHER)


@staff_access
def upload_dataset(request):
    form = CSVUploadForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        uploaded = form.cleaned_data["dataset"]
        try:
            result = validate_csv(uploaded)
        except CSVValidationError as exc:
            form.add_error("dataset", str(exc))
        else:
            batch = ImportBatch.objects.create(
                uploaded_by=request.user,
                filename=uploaded.name,
                total_rows=result["total"],
                successful_rows=result["successful"],
                skipped_rows=result["skipped"],
                corrected_rows=result["corrected"],
                failed_rows=result["failed"],
                prepared_data=result["prepared"],
            )
            ImportIssue.objects.bulk_create(
                [ImportIssue(batch=batch, **issue) for issue in result["issues"]]
            )
            return redirect("academics:batch_detail", pk=batch.pk)
    recent_batches = ImportBatch.objects.select_related("uploaded_by")[:10]
    return render(request, "academics/upload.html", {"form": form, "recent_batches": recent_batches})


@staff_access
def batch_detail(request, pk):
    batch = get_object_or_404(ImportBatch.objects.prefetch_related("issues"), pk=pk)
    return render(
        request,
        "academics/batch_detail.html",
        {"batch": batch, "preview_rows": batch.prepared_data[:10]},
    )


@staff_access
def confirm_import(request, pk):
    if request.method != "POST":
        raise PermissionDenied
    batch = get_object_or_404(ImportBatch, pk=pk)
    if batch.status == ImportBatch.Status.PREVIEW:
        if not batch.prepared_data:
            messages.error(request, "There are no valid rows to import.")
        else:
            import_batch(batch)
            if batch.status == ImportBatch.Status.COMPLETED:
                messages.success(request, "Dataset import completed.")
            else:
                messages.error(request, batch.fatal_error)
    return redirect("academics:batch_detail", pk=batch.pk)


@login_required
def analysis(request):
    role = request.user.effective_role
    allowed_students = authorized_students(request.user)
    records = AcademicRecord.objects.select_related(
        "student", "student__user", "subject", "result", "attendance"
    ).filter(student__in=allowed_students, result__isnull=False, attendance__isnull=False)
    selected_student = request.GET.get("student", "").strip()
    student_options = None
    if role == User.Role.STUDENT:
        pass
    elif role in (User.Role.ADMIN, User.Role.TEACHER):
        student_options = allowed_students.order_by("student_id")
        if selected_student:
            records = records.filter(student__student_id__iexact=selected_student)
    else:
        raise PermissionDenied
    result = performance_statistics(list(records))
    result.update({"student_options": student_options, "selected_student": selected_student})
    return render(request, "academics/analysis.html", result)


@login_required
def visualization_dashboard(request):
    if request.user.effective_role not in (User.Role.ADMIN, User.Role.TEACHER, User.Role.STUDENT):
        raise PermissionDenied

    allowed_students = authorized_students(request.user)
    base_records = AcademicRecord.objects.select_related(
        "student", "student__user", "subject", "result", "attendance"
    ).filter(student__in=allowed_students, result__isnull=False, attendance__isnull=False)

    selected = {
        "student": request.GET.get("student", "").strip(),
        "class_name": request.GET.get("class_name", "").strip(),
        "section": request.GET.get("section", "").strip(),
        "subject": request.GET.get("subject", "").strip(),
        "academic_year": request.GET.get("academic_year", "").strip(),
        "term": request.GET.get("term", "").strip(),
    }
    records = base_records
    if request.user.effective_role != User.Role.STUDENT:
        if selected["student"]:
            records = records.filter(student__student_id__iexact=selected["student"])
        if selected["class_name"]:
            records = records.filter(student__class_name__iexact=selected["class_name"])
        if selected["section"]:
            records = records.filter(student__section__iexact=selected["section"])
    if selected["subject"]:
        records = records.filter(subject__code__iexact=selected["subject"])
    if selected["academic_year"]:
        records = records.filter(academic_year=selected["academic_year"])
    if selected["term"]:
        records = records.filter(term=selected["term"])

    result = visualization_analytics(list(records))
    result.update(
        {
            "selected": selected,
            "show_scope_filters": request.user.effective_role != User.Role.STUDENT,
            "student_options": allowed_students.order_by("student_id"),
            "class_options": allowed_students.order_by("class_name").values_list("class_name", flat=True).distinct(),
            "section_options": allowed_students.order_by("section").values_list("section", flat=True).distinct(),
            "subject_options": Subject.objects.filter(academic_records__in=base_records).distinct().order_by("code"),
            "year_options": base_records.order_by("academic_year").values_list("academic_year", flat=True).distinct(),
            "term_options": AcademicRecord.Term.choices,
        }
    )
    return render(request, "academics/dashboard.html", result)
