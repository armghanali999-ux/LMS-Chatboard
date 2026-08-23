from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from accounts.decorators import role_required
from accounts.models import User

from .forms import StudentProfileForm
from .models import StudentProfile


management_access = role_required(User.Role.ADMIN, User.Role.TEACHER)


@management_access
def student_list(request):
    students = StudentProfile.objects.select_related("user")
    query = request.GET.get("q", "").strip()
    class_filter = request.GET.get("class", "").strip()
    section_filter = request.GET.get("section", "").strip()
    status_filter = request.GET.get("status", "").strip()

    if query:
        students = students.filter(
            Q(student_id__icontains=query)
            | Q(first_name__icontains=query)
            | Q(last_name__icontains=query)
            | Q(email__icontains=query)
            | Q(user__username__icontains=query)
        )
    if class_filter:
        students = students.filter(class_name=class_filter)
    if section_filter:
        students = students.filter(section=section_filter)
    if status_filter:
        students = students.filter(enrollment_status=status_filter)

    filter_query = request.GET.copy()
    filter_query.pop("page", None)
    context = {
        "page_obj": Paginator(students, 10).get_page(request.GET.get("page")),
        "query": query,
        "selected_class": class_filter,
        "selected_section": section_filter,
        "selected_status": status_filter,
        "class_options": StudentProfile.objects.order_by("class_name")
        .values_list("class_name", flat=True)
        .distinct(),
        "section_options": StudentProfile.objects.order_by("section")
        .values_list("section", flat=True)
        .distinct(),
        "status_options": StudentProfile.EnrollmentStatus.choices,
        "filter_query": filter_query.urlencode(),
    }
    return render(request, "students/student_list.html", context)


@login_required
def student_detail(request, pk):
    student = get_object_or_404(StudentProfile.objects.select_related("user"), pk=pk)
    role = request.user.effective_role
    if role == User.Role.STUDENT and student.user_id != request.user.pk:
        raise PermissionDenied
    if role not in (User.Role.ADMIN, User.Role.TEACHER, User.Role.STUDENT):
        raise PermissionDenied
    return render(request, "students/student_detail.html", {"student": student})


@login_required
def my_profile(request):
    if request.user.effective_role != User.Role.STUDENT:
        raise PermissionDenied
    student = get_object_or_404(StudentProfile, user=request.user)
    return redirect("students:detail", pk=student.pk)


@management_access
def student_create(request):
    form = StudentProfileForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        student = form.save()
        messages.success(request, f"Student {student.student_id} was added successfully.")
        return redirect("students:detail", pk=student.pk)
    return render(request, "students/student_form.html", {"form": form, "is_edit": False})


@management_access
def student_update(request, pk):
    student = get_object_or_404(StudentProfile, pk=pk)
    form = StudentProfileForm(request.POST or None, instance=student)
    if request.method == "POST" and form.is_valid():
        student = form.save()
        messages.success(request, f"Student {student.student_id} was updated successfully.")
        return redirect("students:detail", pk=student.pk)
    return render(
        request,
        "students/student_form.html",
        {"form": form, "student": student, "is_edit": True},
    )


@role_required(User.Role.ADMIN)
def student_delete(request, pk):
    student = get_object_or_404(StudentProfile, pk=pk)
    if request.method == "POST":
        student_id = student.student_id
        student.delete()
        messages.success(request, f"Student {student_id} was deleted successfully.")
        return redirect("students:list")
    return render(request, "students/student_confirm_delete.html", {"student": student})
