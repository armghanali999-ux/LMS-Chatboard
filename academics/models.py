from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower

from students.models import StudentProfile


def validate_academic_year(value):
    try:
        start, end = (int(part) for part in value.split("-"))
    except (TypeError, ValueError):
        raise ValidationError("Use academic year format YYYY-YYYY.")
    if len(value) != 9 or end != start + 1:
        raise ValidationError("Academic year must contain consecutive years.")


class ImportBatch(models.Model):
    class Status(models.TextChoices):
        PREVIEW = "PREVIEW", "Awaiting confirmation"
        COMPLETED = "COMPLETED", "Completed"
        FAILED = "FAILED", "Failed"

    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    filename = models.CharField(max_length=255)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PREVIEW)
    total_rows = models.PositiveIntegerField(default=0)
    successful_rows = models.PositiveIntegerField(default=0)
    skipped_rows = models.PositiveIntegerField(default=0)
    corrected_rows = models.PositiveIntegerField(default=0)
    failed_rows = models.PositiveIntegerField(default=0)
    prepared_data = models.JSONField(default=list, blank=True)
    fatal_error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.filename} ({self.get_status_display()})"


class ImportIssue(models.Model):
    class Kind(models.TextChoices):
        CORRECTED = "CORRECTED", "Corrected"
        SKIPPED = "SKIPPED", "Skipped"
        FAILED = "FAILED", "Failed"

    batch = models.ForeignKey(ImportBatch, related_name="issues", on_delete=models.CASCADE)
    row_number = models.PositiveIntegerField()
    kind = models.CharField(max_length=20, choices=Kind.choices)
    message = models.TextField()
    raw_data = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["row_number", "id"]


class Subject(models.Model):
    code = models.CharField(
        max_length=20,
        unique=True,
        validators=[RegexValidator(r"^[A-Za-z0-9-]+$", "Use only letters, numbers, and hyphens.")],
    )
    name = models.CharField(max_length=150)

    class Meta:
        ordering = ["code"]
        constraints = [models.UniqueConstraint(Lower("code"), name="unique_subject_code_ci")]

    def save(self, *args, **kwargs):
        self.code = self.code.strip().upper()
        self.name = self.name.strip()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.code} — {self.name}"


class AcademicRecord(models.Model):
    class Term(models.TextChoices):
        FIRST = "FIRST", "First"
        SECOND = "SECOND", "Second"
        ANNUAL = "ANNUAL", "Annual"

    student = models.ForeignKey(StudentProfile, related_name="academic_records", on_delete=models.CASCADE)
    subject = models.ForeignKey(Subject, related_name="academic_records", on_delete=models.PROTECT)
    academic_year = models.CharField(
        max_length=9,
        validators=[validate_academic_year],
    )
    term = models.CharField(max_length=10, choices=Term.choices)
    import_batch = models.ForeignKey(
        ImportBatch, related_name="academic_records", on_delete=models.SET_NULL, blank=True, null=True
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["student__student_id", "academic_year", "term", "subject__code"]
        constraints = [
            models.UniqueConstraint(
                fields=["student", "subject", "academic_year", "term"],
                name="unique_student_subject_period",
            )
        ]


class Result(models.Model):
    class Grade(models.TextChoices):
        A_PLUS = "A+", "A+"
        A = "A", "A"
        B = "B", "B"
        C = "C", "C"
        D = "D", "D"
        F = "F", "F"

    academic_record = models.OneToOneField(AcademicRecord, related_name="result", on_delete=models.CASCADE)
    marks_obtained = models.DecimalField(max_digits=7, decimal_places=2)
    max_marks = models.DecimalField(max_digits=7, decimal_places=2)
    grade = models.CharField(max_length=2, choices=Grade.choices)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(marks_obtained__gte=0), name="result_marks_nonnegative"),
            models.CheckConstraint(condition=Q(max_marks__gt=0), name="result_max_marks_positive"),
            models.CheckConstraint(condition=Q(marks_obtained__lte=F("max_marks")), name="result_marks_within_max"),
        ]

    @property
    def percentage(self):
        return float(self.marks_obtained / self.max_marks * 100)


class Attendance(models.Model):
    academic_record = models.OneToOneField(AcademicRecord, related_name="attendance", on_delete=models.CASCADE)
    percentage = models.DecimalField(
        max_digits=5, decimal_places=2, validators=[MinValueValidator(0), MaxValueValidator(100)]
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(percentage__gte=0) & Q(percentage__lte=100),
                name="attendance_percentage_range",
            )
        ]
