import pandas as pd

from academics.access import authorized_students
from academics.models import AcademicRecord, Subject


def report_filter_context(user, params, student=None, allow_scope_filters=True):
    """Return an authorized record queryset plus safe report filter options."""
    allowed = authorized_students(user)
    base_records = AcademicRecord.objects.select_related(
        "student", "student__user", "subject", "result", "attendance"
    ).filter(student__in=allowed, result__isnull=False, attendance__isnull=False)
    if student is not None:
        base_records = base_records.filter(student=student)

    selected = {
        "student": params.get("student", "").strip(),
        "class_name": params.get("class_name", "").strip(),
        "section": params.get("section", "").strip(),
        "subject": params.get("subject", "").strip(),
        "academic_year": params.get("academic_year", "").strip(),
        "term": params.get("term", "").strip(),
    }
    records = base_records
    if allow_scope_filters and student is None:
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

    return {
        "records": records,
        "selected": selected,
        "student_options": allowed.order_by("student_id"),
        "class_options": allowed.order_by("class_name").values_list("class_name", flat=True).distinct(),
        "section_options": allowed.order_by("section").values_list("section", flat=True).distinct(),
        "subject_options": Subject.objects.filter(academic_records__in=base_records).distinct().order_by("code"),
        "year_options": base_records.order_by("academic_year").values_list("academic_year", flat=True).distinct(),
        "term_options": AcademicRecord.Term.choices,
    }


def student_summary_rows(rows):
    if not rows:
        return []
    frame = pd.DataFrame(rows)
    grouped = frame.groupby(["student_id", "student"], as_index=False).agg(
        average_marks=("percentage", "mean"),
        average_attendance=("attendance", "mean"),
        record_count=("percentage", "size"),
        subject_count=("subject_code", "nunique"),
        passed=("percentage", lambda values: int((values >= 50).sum())),
    )
    grouped["pass_rate"] = grouped["passed"] / grouped["record_count"] * 100
    grouped = grouped.round({"average_marks": 2, "average_attendance": 2, "pass_rate": 2})
    return grouped.sort_values(["average_marks", "student_id"], ascending=[False, True]).to_dict("records")


def filter_prediction_rows(predictions, selected):
    output = predictions
    if selected.get("subject"):
        output = [item for item in output if item["subject_code"].casefold() == selected["subject"].casefold()]
    if selected.get("academic_year"):
        output = [item for item in output if item["academic_year"] == selected["academic_year"]]
    if selected.get("term"):
        term_labels = dict(AcademicRecord.Term.choices)
        output = [item for item in output if item["term"] == term_labels.get(selected["term"])]
    return output
