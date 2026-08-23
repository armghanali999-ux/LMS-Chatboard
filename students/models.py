from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models.functions import Lower


class StudentProfile(models.Model):
    class EnrollmentStatus(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        INACTIVE = "INACTIVE", "Inactive"
        GRADUATED = "GRADUATED", "Graduated"

    student_id = models.CharField(
        max_length=20,
        unique=True,
        validators=[
            RegexValidator(
                regex=r"^[A-Za-z0-9-]+$",
                message="Student ID may contain only letters, numbers, and hyphens.",
            )
        ],
    )
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="student_profile",
        limit_choices_to={"role": "STUDENT", "is_superuser": False},
    )
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    date_of_birth = models.DateField(blank=True, null=True)
    class_name = models.CharField("class", max_length=100)
    section = models.CharField(max_length=50)
    enrollment_date = models.DateField()
    enrollment_status = models.CharField(
        max_length=20,
        choices=EnrollmentStatus.choices,
        default=EnrollmentStatus.ACTIVE,
    )
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    guardian_name = models.CharField(max_length=150, blank=True)
    guardian_phone = models.CharField(max_length=30, blank=True)
    address = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["student_id"]
        verbose_name = "student profile"
        verbose_name_plural = "student profiles"
        constraints = [
            models.UniqueConstraint(Lower("student_id"), name="unique_student_id_ci")
        ]

    def clean(self):
        super().clean()
        self.student_id = self.student_id.strip().upper()
        duplicate = type(self).objects.filter(student_id__iexact=self.student_id)
        if self.pk:
            duplicate = duplicate.exclude(pk=self.pk)
        if duplicate.exists():
            raise ValidationError({"student_id": "A student with this student ID already exists."})

        if self.user_id and (
            self.user.role != self.user.Role.STUDENT or self.user.is_superuser
        ):
            raise ValidationError({"user": "Select an account with the Student role."})

    def save(self, *args, **kwargs):
        self.student_id = self.student_id.strip().upper()
        super().save(*args, **kwargs)

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}".strip()

    def __str__(self):
        return f"{self.student_id} — {self.full_name}"
