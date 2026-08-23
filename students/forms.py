from django import forms
from django.db.models import Q

from accounts.models import User

from .models import StudentProfile


class StudentProfileForm(forms.ModelForm):
    class Meta:
        model = StudentProfile
        fields = [
            "student_id",
            "user",
            "first_name",
            "last_name",
            "date_of_birth",
            "class_name",
            "section",
            "enrollment_date",
            "enrollment_status",
            "email",
            "phone",
            "guardian_name",
            "guardian_phone",
            "address",
        ]
        widgets = {
            "date_of_birth": forms.DateInput(attrs={"type": "date"}),
            "enrollment_date": forms.DateInput(attrs={"type": "date"}),
            "address": forms.Textarea(attrs={"rows": 3}),
        }
        help_texts = {
            "student_id": "Unique ID using letters, numbers, or hyphens.",
            "user": "Choose the Student account that owns this profile.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        available_accounts = User.objects.filter(
            role=User.Role.STUDENT,
            is_superuser=False,
            is_active=True,
        )
        if self.instance.pk:
            available_accounts = available_accounts.filter(
                Q(student_profile__isnull=True) | Q(pk=self.instance.user_id)
            )
        else:
            available_accounts = available_accounts.filter(student_profile__isnull=True)
        self.fields["user"].queryset = available_accounts.order_by("username")

        for field in self.fields.values():
            field.widget.attrs["class"] = "form-select" if isinstance(
                field.widget, forms.Select
            ) else "form-control"

    def clean_student_id(self):
        student_id = self.cleaned_data["student_id"].strip().upper()
        duplicate = StudentProfile.objects.filter(student_id__iexact=student_id)
        if self.instance.pk:
            duplicate = duplicate.exclude(pk=self.instance.pk)
        if duplicate.exists():
            raise forms.ValidationError("A student with this student ID already exists.")
        return student_id

    def clean_user(self):
        user = self.cleaned_data["user"]
        if user.effective_role != User.Role.STUDENT:
            raise forms.ValidationError("Select an account with the Student role.")
        return user
