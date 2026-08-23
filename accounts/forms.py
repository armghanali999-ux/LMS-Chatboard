from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.core.validators import RegexValidator
from django.db import transaction
from django.utils import timezone

from students.models import StudentProfile

from .models import User


class BootstrapAuthenticationForm(AuthenticationForm):
    username = forms.CharField(
        widget=forms.TextInput(
            attrs={"class": "form-control", "placeholder": "Username", "autofocus": True}
        )
    )
    password = forms.CharField(
        strip=False,
        widget=forms.PasswordInput(attrs={"class": "form-control", "placeholder": "Password"}),
    )


class SignUpForm(UserCreationForm):
    role = forms.ChoiceField(
        choices=((User.Role.STUDENT, "Student"), (User.Role.TEACHER, "Teacher")),
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    first_name = forms.CharField(max_length=150)
    last_name = forms.CharField(max_length=150)
    email = forms.EmailField()
    student_id = forms.CharField(
        max_length=20,
        required=False,
        validators=[
            RegexValidator(
                r"^[A-Za-z0-9-]+$",
                "Student ID may contain only letters, numbers, and hyphens.",
            )
        ],
    )
    class_name = forms.CharField(label="Class", max_length=100, required=False)
    section = forms.CharField(max_length=50, required=False)
    date_of_birth = forms.DateField(
        required=False, widget=forms.DateInput(attrs={"type": "date"})
    )
    phone = forms.CharField(max_length=30, required=False)

    class Meta(UserCreationForm.Meta):
        model = User
        fields = (
            "role", "username", "first_name", "last_name", "email", "student_id",
            "class_name", "section", "date_of_birth", "phone", "password1", "password2",
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if "class" not in field.widget.attrs:
                field.widget.attrs["class"] = (
                    "form-select" if isinstance(field.widget, forms.Select) else "form-control"
                )

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def clean(self):
        cleaned = super().clean()
        role = cleaned.get("role")
        if role not in (User.Role.STUDENT, User.Role.TEACHER):
            self.add_error("role", "Choose either Student or Teacher.")
            return cleaned
        if role == User.Role.STUDENT:
            for field_name in ("student_id", "class_name", "section"):
                if not cleaned.get(field_name):
                    self.add_error(field_name, "This field is required for Student accounts.")
            student_id = cleaned.get("student_id", "").strip().upper()
            if student_id and StudentProfile.objects.filter(student_id__iexact=student_id).exists():
                self.add_error("student_id", "A student with this student ID already exists.")
            cleaned["student_id"] = student_id
        return cleaned

    @transaction.atomic
    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = self.cleaned_data["role"]
        user.first_name = self.cleaned_data["first_name"].strip()
        user.last_name = self.cleaned_data["last_name"].strip()
        user.email = self.cleaned_data["email"]
        # Teacher registration is a request, not proof of employment. An
        # administrator must review and activate the account in Django admin.
        if user.role == User.Role.TEACHER:
            user.is_active = False
        if not commit:
            return user
        user.save()
        if user.role == User.Role.STUDENT:
            profile = StudentProfile(
                user=user,
                student_id=self.cleaned_data["student_id"],
                first_name=user.first_name,
                last_name=user.last_name,
                email=user.email,
                class_name=self.cleaned_data["class_name"].strip(),
                section=self.cleaned_data["section"].strip(),
                date_of_birth=self.cleaned_data.get("date_of_birth"),
                phone=self.cleaned_data.get("phone", "").strip(),
                enrollment_date=timezone.localdate(),
            )
            profile.full_clean()
            profile.save()
        return user
