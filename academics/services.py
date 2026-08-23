import io
import re
import base64
import os
from decimal import Decimal

import numpy as np
import pandas as pd
from django.conf import settings

os.environ.setdefault("MPLCONFIGDIR", str(settings.BASE_DIR / ".matplotlib-cache"))

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from django.db import transaction
from django.utils import timezone

from students.models import StudentProfile

from .models import AcademicRecord, Attendance, ImportBatch, ImportIssue, Result, Subject


EXPECTED_COLUMNS = [
    "student_id", "subject_code", "subject_name", "academic_year", "term",
    "marks_obtained", "max_marks", "grade", "attendance_percentage",
]
GRADE_VALUES = {"A+", "A", "B", "C", "D", "F"}
TERM_ALIASES = {
    "FIRST": AcademicRecord.Term.FIRST, "1": AcademicRecord.Term.FIRST,
    "SECOND": AcademicRecord.Term.SECOND, "2": AcademicRecord.Term.SECOND,
    "ANNUAL": AcademicRecord.Term.ANNUAL, "FINAL": AcademicRecord.Term.ANNUAL,
}


class CSVValidationError(Exception):
    pass


def calculated_grade(percentage):
    if percentage >= 90: return "A+"
    if percentage >= 80: return "A"
    if percentage >= 70: return "B"
    if percentage >= 60: return "C"
    if percentage >= 50: return "D"
    return "F"


def _number(value, label):
    try:
        number = float(pd.to_numeric(value, errors="raise"))
    except (TypeError, ValueError):
        raise ValueError(f"{label} must be numeric.")
    if not np.isfinite(number):
        raise ValueError(f"{label} must be a finite number.")
    return round(number, 2)


def validate_csv(uploaded_file):
    try:
        content = uploaded_file.read().decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise CSVValidationError("CSV must use UTF-8 encoding.") from exc
    if not content.strip():
        raise CSVValidationError("The uploaded CSV file is empty.")
    try:
        frame = pd.read_csv(io.StringIO(content), dtype=str, keep_default_na=False, on_bad_lines="error")
    except (pd.errors.EmptyDataError, pd.errors.ParserError) as exc:
        raise CSVValidationError(f"Malformed CSV: {exc}") from exc

    frame.columns = [str(column).strip().lower() for column in frame.columns]
    missing = sorted(set(EXPECTED_COLUMNS) - set(frame.columns))
    unsupported = sorted(set(frame.columns) - set(EXPECTED_COLUMNS))
    if missing or unsupported:
        parts = []
        if missing: parts.append("Missing columns: " + ", ".join(missing))
        if unsupported: parts.append("Unsupported columns: " + ", ".join(unsupported))
        raise CSVValidationError(". ".join(parts) + ".")
    if frame.empty:
        raise CSVValidationError("The CSV contains headers but no data rows.")
    if len(frame) > 5000:
        raise CSVValidationError("A single import may contain at most 5,000 rows.")

    attendance_values = pd.to_numeric(
        frame["attendance_percentage"].replace("", np.nan), errors="coerce"
    )
    attendance_values = attendance_values[(attendance_values >= 0) & (attendance_values <= 100)]
    attendance_fill = round(float(np.nanmedian(attendance_values)), 2) if len(attendance_values) else 0.0
    student_map = {
        student.student_id.upper(): student.pk for student in StudentProfile.objects.only("pk", "student_id")
    }
    prepared, issues, seen = [], [], {}
    corrected_count = skipped_count = failed_count = 0

    for index, series in frame.iterrows():
        row_number = int(index) + 2
        raw = {column: str(series[column]) for column in EXPECTED_COLUMNS}
        values = {key: value.strip() for key, value in raw.items()}
        corrections = []
        try:
            student_id = values["student_id"].upper()
            subject_code = values["subject_code"].upper()
            if not student_id or student_id not in student_map:
                raise ValueError("Student ID does not match an existing student profile.")
            if not re.fullmatch(r"[A-Z0-9-]+", subject_code):
                raise ValueError("Subject code may contain only letters, numbers, and hyphens.")
            subject_name = values["subject_name"]
            if not subject_name:
                subject_name = subject_code.replace("-", " ").title()
                corrections.append("Missing subject name generated from subject code")

            year = values["academic_year"]
            match = re.fullmatch(r"(\d{4})-(\d{4})", year)
            if not match or int(match.group(2)) != int(match.group(1)) + 1:
                raise ValueError("Academic year must use consecutive years in YYYY-YYYY format.")
            term_raw = values["term"].upper()
            if not term_raw:
                term = AcademicRecord.Term.ANNUAL
                corrections.append("Missing term set to Annual")
            elif term_raw in TERM_ALIASES:
                term = TERM_ALIASES[term_raw]
                if term_raw in {"1", "2", "FINAL"}: corrections.append("Term normalized")
            else:
                raise ValueError("Term must be First, Second, or Annual.")

            if not values["marks_obtained"]:
                raise ValueError("Marks obtained is required.")
            marks = _number(values["marks_obtained"], "Marks obtained")
            if values["max_marks"]:
                max_marks = _number(values["max_marks"], "Maximum marks")
            else:
                max_marks = 100.0
                corrections.append("Missing maximum marks set to 100")
            if max_marks <= 0 or marks < 0 or marks > max_marks:
                raise ValueError("Marks must be between 0 and the positive maximum marks.")
            percentage = round(marks / max_marks * 100, 2)

            if values["attendance_percentage"]:
                attendance = _number(values["attendance_percentage"], "Attendance")
            else:
                attendance = attendance_fill
                corrections.append(f"Missing attendance filled with {attendance_fill}")
            if attendance < 0 or attendance > 100:
                raise ValueError("Attendance must be between 0 and 100.")

            grade_raw = values["grade"].upper().replace(" ", "")
            derived_grade = calculated_grade(percentage)
            if grade_raw and grade_raw not in GRADE_VALUES:
                raise ValueError("Grade must be one of A+, A, B, C, D, or F.")
            if not grade_raw:
                grade = derived_grade
                corrections.append(f"Missing grade calculated as {grade}")
            elif grade_raw != derived_grade:
                grade = derived_grade
                corrections.append(f"Grade corrected from {grade_raw} to {grade}")
            else:
                grade = grade_raw

            normalized = {
                "row_number": row_number, "student_id": student_id, "student_pk": student_map[student_id],
                "subject_code": subject_code, "subject_name": subject_name, "academic_year": year,
                "term": str(term), "marks_obtained": marks, "max_marks": max_marks,
                "grade": grade, "attendance_percentage": attendance,
            }
            key = (student_id, subject_code, year, str(term))
            comparable = {key_name: value for key_name, value in normalized.items() if key_name != "row_number"}
            if key in seen:
                kind = ImportIssue.Kind.SKIPPED if seen[key] == comparable else ImportIssue.Kind.FAILED
                message = "Exact duplicate row in this file." if kind == ImportIssue.Kind.SKIPPED else "Conflicting duplicate row in this file."
                issues.append({"row_number": row_number, "kind": kind, "message": message, "raw_data": raw})
                if kind == ImportIssue.Kind.SKIPPED: skipped_count += 1
                else: failed_count += 1
                continue
            seen[key] = comparable
            prepared.append(normalized)
            if corrections:
                corrected_count += 1
                issues.append({"row_number": row_number, "kind": ImportIssue.Kind.CORRECTED, "message": "; ".join(corrections) + ".", "raw_data": raw})
        except ValueError as exc:
            failed_count += 1
            issues.append({"row_number": row_number, "kind": ImportIssue.Kind.FAILED, "message": str(exc), "raw_data": raw})

    return {
        "total": len(frame), "prepared": prepared, "issues": issues,
        "successful": len(prepared), "skipped": skipped_count,
        "corrected": corrected_count, "failed": failed_count,
    }


def import_batch(batch):
    if batch.status != ImportBatch.Status.PREVIEW:
        return batch
    skipped, failed, successful = batch.skipped_rows, batch.failed_rows, 0
    new_issues = []
    try:
        with transaction.atomic():
            for row in batch.prepared_data:
                student = StudentProfile.objects.get(pk=row["student_pk"])
                subject, created = Subject.objects.get_or_create(
                    code=row["subject_code"], defaults={"name": row["subject_name"]}
                )
                if not created and subject.name.casefold() != row["subject_name"].casefold():
                    failed += 1
                    new_issues.append(ImportIssue(batch=batch, row_number=row["row_number"], kind=ImportIssue.Kind.FAILED, message=f"Subject code already exists as '{subject.name}'."))
                    continue
                record = AcademicRecord.objects.filter(
                    student=student, subject=subject, academic_year=row["academic_year"], term=row["term"]
                ).select_related("result", "attendance").first()
                if record:
                    exact = (
                        record.result.marks_obtained == Decimal(str(row["marks_obtained"]))
                        and record.result.max_marks == Decimal(str(row["max_marks"]))
                        and record.result.grade == row["grade"]
                        and record.attendance.percentage == Decimal(str(row["attendance_percentage"]))
                    )
                    kind = ImportIssue.Kind.SKIPPED if exact else ImportIssue.Kind.FAILED
                    message = "Record already imported; exact duplicate skipped." if exact else "An academic record already exists with different values."
                    new_issues.append(ImportIssue(batch=batch, row_number=row["row_number"], kind=kind, message=message))
                    if exact: skipped += 1
                    else: failed += 1
                    continue
                record = AcademicRecord.objects.create(
                    student=student, subject=subject, academic_year=row["academic_year"],
                    term=row["term"], import_batch=batch,
                )
                Result.objects.create(
                    academic_record=record, marks_obtained=row["marks_obtained"],
                    max_marks=row["max_marks"], grade=row["grade"],
                )
                Attendance.objects.create(academic_record=record, percentage=row["attendance_percentage"])
                successful += 1
            ImportIssue.objects.bulk_create(new_issues)
            batch.status = ImportBatch.Status.COMPLETED
            batch.successful_rows = successful
            batch.skipped_rows = skipped
            batch.failed_rows = failed
            batch.prepared_data = []
            batch.completed_at = timezone.now()
            batch.save()
    except Exception as exc:
        batch.status = ImportBatch.Status.FAILED
        batch.fatal_error = f"Import rolled back: {exc}"
        batch.successful_rows = 0
        batch.failed_rows = batch.total_rows
        batch.save(update_fields=["status", "fatal_error", "successful_rows", "failed_rows"])
    return batch


def performance_statistics(records):
    rows = [
        {
            "student": record.student.full_name, "student_id": record.student.student_id,
            "subject": record.subject.name, "subject_code": record.subject.code,
            "marks_obtained": float(record.result.marks_obtained),
            "max_marks": float(record.result.max_marks),
            "percentage": record.result.percentage, "attendance": float(record.attendance.percentage),
            "grade": record.result.grade, "year": record.academic_year, "term": record.get_term_display(),
        }
        for record in records
    ]
    if not rows:
        return {"rows": [], "summary": None, "subjects": [], "patterns": []}
    frame = pd.DataFrame(rows)
    summary = {
        "count": int(len(frame)), "mean": round(float(frame["percentage"].mean()), 2),
        "median": round(float(frame["percentage"].median()), 2),
        "minimum": round(float(frame["percentage"].min()), 2),
        "maximum": round(float(frame["percentage"].max()), 2),
        "std_dev": round(float(np.std(frame["percentage"], ddof=0)), 2),
        "attendance_mean": round(float(frame["attendance"].mean()), 2),
        "pass_rate": round(float((frame["percentage"] >= 50).mean() * 100), 2),
    }
    grouped = frame.groupby(["subject_code", "subject"], as_index=False).agg(
        average=("percentage", "mean"), attendance=("attendance", "mean"), records=("percentage", "size")
    ).round(2)
    subjects = grouped.to_dict("records")
    patterns = []
    best = grouped.loc[grouped["average"].idxmax()]
    worst = grouped.loc[grouped["average"].idxmin()]
    patterns.append(f"Strongest subject: {best['subject']} ({best['average']:.2f}% average).")
    patterns.append(f"Lowest-performing subject: {worst['subject']} ({worst['average']:.2f}% average).")
    at_risk = int(((frame["percentage"] < 50) | (frame["attendance"] < 75)).sum())
    patterns.append(f"{at_risk} record(s) meet the attention threshold: score below 50% or attendance below 75%.")
    if len(frame) >= 2 and frame["percentage"].nunique() > 1 and frame["attendance"].nunique() > 1:
        correlation = float(np.corrcoef(frame["attendance"], frame["percentage"])[0, 1])
        patterns.append(f"Attendance-to-score correlation is {correlation:.2f}.")
    return {"rows": rows, "summary": summary, "subjects": subjects, "patterns": patterns}


CHART_COLORS = {
    "navy": "#162a58",
    "blue": "#3974c6",
    "gold": "#e6a817",
    "green": "#2e8b72",
    "red": "#c94f5d",
    "gray": "#748096",
}


def _chart_image(figure):
    """Render a Matplotlib figure as an embeddable PNG data URI."""
    buffer = io.BytesIO()
    FigureCanvasAgg(figure).print_png(buffer)
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    figure.clear()
    return f"data:image/png;base64,{encoded}"


def _figure(title, ylabel=None):
    figure = Figure(figsize=(6.4, 3.8), dpi=110, facecolor="white", layout="constrained")
    axis = figure.subplots()
    axis.set_title(title, loc="left", fontsize=12, fontweight="bold", color=CHART_COLORS["navy"])
    if ylabel:
        axis.set_ylabel(ylabel, fontsize=9)
    axis.tick_params(labelsize=8, colors="#465168")
    axis.spines[["top", "right"]].set_visible(False)
    axis.grid(axis="y", color="#e8ebf1", linewidth=.8, zorder=0)
    return figure, axis


def visualization_analytics(records):
    """Calculate Phase 5 metrics and chart images from authorized records."""
    statistics = performance_statistics(records)
    if not statistics["rows"]:
        return {
            **statistics,
            "chart_images": {},
            "grade_distribution": [],
            "attendance_bands": [],
            "pass_fail": {"pass": 0, "fail": 0},
            "student_count": 0,
        }

    frame = pd.DataFrame(statistics["rows"])
    grade_order = ["A+", "A", "B", "C", "D", "F"]
    grade_counts = frame["grade"].value_counts().reindex(grade_order, fill_value=0)
    pass_count = int((frame["percentage"] >= 50).sum())
    fail_count = int(len(frame) - pass_count)
    attendance_counts = pd.cut(
        frame["attendance"],
        bins=[-0.01, 59.99, 74.99, 89.99, 100],
        labels=["Below 60%", "60–74%", "75–89%", "90–100%"],
        include_lowest=True,
    ).value_counts(sort=False)

    figure, axis = _figure("Subject-wise average marks", "Average marks (%)")
    subject_frame = pd.DataFrame(statistics["subjects"])
    bars = axis.bar(
        subject_frame["subject_code"], subject_frame["average"],
        color=CHART_COLORS["blue"], zorder=2,
    )
    axis.set_ylim(0, 100)
    axis.bar_label(bars, fmt="%.1f%%", padding=3, fontsize=8)
    subject_chart = _chart_image(figure)

    figure, axis = _figure("Attendance analysis", "Academic records")
    bars = axis.bar(
        attendance_counts.index.astype(str), attendance_counts.values,
        color=[CHART_COLORS["red"], CHART_COLORS["gold"], CHART_COLORS["blue"], CHART_COLORS["green"]],
        zorder=2,
    )
    axis.bar_label(bars, padding=3, fontsize=8)
    axis.tick_params(axis="x", rotation=15)
    attendance_chart = _chart_image(figure)

    figure, axis = _figure("Grade distribution", "Academic records")
    bars = axis.bar(grade_counts.index, grade_counts.values, color=CHART_COLORS["navy"], zorder=2)
    axis.bar_label(bars, padding=3, fontsize=8)
    grade_chart = _chart_image(figure)

    figure, axis = _figure("Attendance versus marks", "Marks (%)")
    passed = frame[frame["percentage"] >= 50]
    failed = frame[frame["percentage"] < 50]
    if not passed.empty:
        axis.scatter(passed["attendance"], passed["percentage"], color=CHART_COLORS["green"], label="Pass", s=42, alpha=.85)
    if not failed.empty:
        axis.scatter(failed["attendance"], failed["percentage"], color=CHART_COLORS["red"], label="Fail", s=42, alpha=.85)
    axis.set_xlabel("Attendance (%)", fontsize=9)
    axis.set_xlim(0, 100)
    axis.set_ylim(0, 100)
    axis.legend(frameon=False, fontsize=8)
    scatter_chart = _chart_image(figure)

    figure = Figure(figsize=(6.4, 3.8), dpi=110, facecolor="white", layout="constrained")
    axis = figure.subplots()
    axis.set_title("Pass/fail ratio", loc="left", fontsize=12, fontweight="bold", color=CHART_COLORS["navy"])
    values = [pass_count, fail_count]
    axis.pie(
        values,
        labels=["Pass", "Fail"],
        colors=[CHART_COLORS["green"], CHART_COLORS["red"]],
        autopct=lambda value: f"{value:.1f}%" if value else "",
        startangle=90,
        wedgeprops={"width": .46, "edgecolor": "white"},
        textprops={"fontsize": 9},
    )
    axis.axis("equal")
    pass_fail_chart = _chart_image(figure)

    return {
        **statistics,
        "student_count": int(frame["student_id"].nunique()),
        "grade_distribution": [
            {"grade": grade, "count": int(count)} for grade, count in grade_counts.items()
        ],
        "attendance_bands": [
            {"band": str(band), "count": int(count)} for band, count in attendance_counts.items()
        ],
        "pass_fail": {"pass": pass_count, "fail": fail_count},
        "chart_images": {
            "subjects": subject_chart,
            "attendance": attendance_chart,
            "grades": grade_chart,
            "scatter": scatter_chart,
            "pass_fail": pass_fail_chart,
        },
    }
