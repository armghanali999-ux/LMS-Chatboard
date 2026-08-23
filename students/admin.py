from django.contrib import admin

from .models import StudentProfile


@admin.register(StudentProfile)
class StudentProfileAdmin(admin.ModelAdmin):
    list_display = (
        "student_id",
        "first_name",
        "last_name",
        "class_name",
        "section",
        "enrollment_status",
    )
    list_filter = ("enrollment_status", "class_name", "section")
    search_fields = ("student_id", "first_name", "last_name", "email", "user__username")
    autocomplete_fields = ("user",)
