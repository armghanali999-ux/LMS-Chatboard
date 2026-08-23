from datetime import date
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from chatbot.models import TeacherClassAccess
from students.models import StudentProfile

from .models import AcademicRecord, Attendance, ImportBatch, Result, Subject
from .services import import_batch, visualization_analytics


HEADER = "student_id,subject_code,subject_name,academic_year,term,marks_obtained,max_marks,grade,attendance_percentage\n"


class AcademicImportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(username="dataadmin", password="SafePass123!")
        cls.teacher = User.objects.create_user(
            username="datateacher", password="SafePass123!", role=User.Role.TEACHER
        )
        cls.student_user = User.objects.create_user(
            username="datastudent", password="SafePass123!", role=User.Role.STUDENT
        )
        cls.other_user = User.objects.create_user(username="otherdata", role=User.Role.STUDENT)
        cls.student = StudentProfile.objects.create(
            student_id="DATA-001", user=cls.student_user, first_name="Data", last_name="Student",
            class_name="10", section="A", enrollment_date=date(2025, 8, 1),
        )
        cls.other_student = StudentProfile.objects.create(
            student_id="DATA-002", user=cls.other_user, first_name="Other", last_name="Student",
            class_name="10", section="B", enrollment_date=date(2025, 8, 1),
        )
        TeacherClassAccess.objects.create(teacher=cls.teacher, class_name="10", section="")

    def csv_file(self, rows, name="records.csv"):
        return SimpleUploadedFile(name, (HEADER + rows).encode(), content_type="text/csv")

    def upload(self, rows, user=None):
        self.client.force_login(user or self.teacher)
        return self.client.post(reverse("academics:upload"), {"dataset": self.csv_file(rows)})

    def test_valid_csv_preview_and_confirm_import(self):
        response = self.upload(
            "DATA-001,MATH,Mathematics,2025-2026,First,82,100,A,91\n"
            "DATA-001,ENG,English,2025-2026,First,74,100,B,86\n"
        )
        batch = ImportBatch.objects.get()
        self.assertRedirects(response, reverse("academics:batch_detail", args=[batch.pk]))
        self.assertEqual(batch.successful_rows, 2)
        self.assertEqual(AcademicRecord.objects.count(), 0)

        response = self.client.post(reverse("academics:confirm_import", args=[batch.pk]))
        self.assertRedirects(response, reverse("academics:batch_detail", args=[batch.pk]))
        batch.refresh_from_db()
        self.assertEqual(batch.status, ImportBatch.Status.COMPLETED)
        self.assertEqual(AcademicRecord.objects.count(), 2)
        self.assertEqual(Result.objects.count(), 2)
        self.assertEqual(Attendance.objects.count(), 2)

    def test_cleaning_invalid_rows_and_in_file_duplicates_are_reported(self):
        response = self.upload(
            "DATA-001,MATH,,2025-2026,,80,,,90\n"
            "DATA-001,MATH,,2025-2026,,80,,,90\n"
            "DATA-002,ENG,English,2025-2026,First,120,100,A,80\n"
        )
        self.assertEqual(response.status_code, 302)
        batch = ImportBatch.objects.get()
        self.assertEqual(batch.total_rows, 3)
        self.assertEqual(batch.successful_rows, 1)
        self.assertEqual(batch.corrected_rows, 1)
        self.assertEqual(batch.skipped_rows, 1)
        self.assertEqual(batch.failed_rows, 1)
        self.assertEqual(batch.issues.count(), 3)

    def test_unsupported_empty_bad_columns_and_malformed_csv_are_rejected(self):
        self.client.force_login(self.admin)
        cases = [
            (SimpleUploadedFile("records.txt", b"not csv"), "Unsupported file type"),
            (SimpleUploadedFile("empty.csv", b""), "empty"),
            (SimpleUploadedFile("columns.csv", b"student_id,bad_column\nDATA-001,x\n"), "Missing columns"),
            (SimpleUploadedFile("broken.csv", (HEADER + 'DATA-001,"MATH,Math\n').encode()), "Malformed CSV"),
        ]
        for uploaded, error in cases:
            with self.subTest(error=error):
                response = self.client.post(reverse("academics:upload"), {"dataset": uploaded})
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, error)
        self.assertEqual(ImportBatch.objects.count(), 0)

    def test_duplicate_import_is_skipped_without_overwriting(self):
        row = "DATA-001,MATH,Mathematics,2025-2026,Annual,70,100,B,80\n"
        self.upload(row)
        first = ImportBatch.objects.get()
        self.client.post(reverse("academics:confirm_import", args=[first.pk]))
        self.upload(row)
        second = ImportBatch.objects.order_by("-pk").first()
        self.client.post(reverse("academics:confirm_import", args=[second.pk]))
        second.refresh_from_db()
        self.assertEqual(AcademicRecord.objects.count(), 1)
        self.assertEqual(second.successful_rows, 0)
        self.assertEqual(second.skipped_rows, 1)
        self.assertIn("exact duplicate", second.issues.last().message.lower())

    def test_unexpected_import_failure_rolls_back_all_records(self):
        self.upload(
            "DATA-001,MATH,Mathematics,2025-2026,First,80,100,A,90\n"
            "DATA-002,ENG,English,2025-2026,First,70,100,B,80\n"
        )
        batch = ImportBatch.objects.get()
        real_create = Attendance.objects.create
        calls = {"count": 0}

        def fail_second(**kwargs):
            calls["count"] += 1
            if calls["count"] == 2:
                raise RuntimeError("simulated serious failure")
            return real_create(**kwargs)

        with patch("academics.services.Attendance.objects.create", side_effect=fail_second):
            import_batch(batch)
        batch.refresh_from_db()
        self.assertEqual(batch.status, ImportBatch.Status.FAILED)
        self.assertIn("rolled back", batch.fatal_error.lower())
        self.assertEqual(AcademicRecord.objects.count(), 0)
        self.assertEqual(Subject.objects.count(), 0)

    def test_upload_permissions_and_student_analysis_are_scoped(self):
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(reverse("academics:upload")).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("academics:analysis")).status_code, 302)
        self.assertEqual(self.client.get(reverse("academics:upload")).status_code, 302)

        self.upload("DATA-001,MATH,Mathematics,2025-2026,First,80,100,A,90\n")
        batch = ImportBatch.objects.get()
        self.client.post(reverse("academics:confirm_import", args=[batch.pk]))
        self.client.force_login(self.student_user)
        response = self.client.get(reverse("academics:analysis"), {"student": "DATA-002"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual({row["student_id"] for row in response.context["rows"]}, {"DATA-001"})

    def test_statistics_and_patterns_are_generated(self):
        self.upload(
            "DATA-001,MATH,Mathematics,2025-2026,First,90,100,A+,95\n"
            "DATA-002,ENG,English,2025-2026,First,50,100,D,60\n"
        )
        batch = ImportBatch.objects.get()
        self.client.post(reverse("academics:confirm_import", args=[batch.pk]))
        response = self.client.get(reverse("academics:analysis"))
        self.assertEqual(response.context["summary"]["mean"], 70.0)
        self.assertEqual(response.context["summary"]["pass_rate"], 100.0)
        self.assertGreaterEqual(len(response.context["patterns"]), 3)
        self.assertContains(response, "Strongest subject")


class VisualizationDashboardTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(username="visualadmin", password="SafePass123!")
        cls.teacher = User.objects.create_user(
            username="visualteacher", password="SafePass123!", role=User.Role.TEACHER
        )
        cls.empty_teacher = User.objects.create_user(
            username="emptyteacher", password="SafePass123!", role=User.Role.TEACHER
        )
        cls.student_user = User.objects.create_user(
            username="visualstudent", password="SafePass123!", role=User.Role.STUDENT
        )
        cls.other_user = User.objects.create_user(
            username="visualother", password="SafePass123!", role=User.Role.STUDENT
        )
        cls.student = StudentProfile.objects.create(
            student_id="VIS-001", user=cls.student_user, first_name="Visual", last_name="Student",
            class_name="10", section="A", enrollment_date=date(2025, 8, 1),
        )
        cls.other_student = StudentProfile.objects.create(
            student_id="VIS-002", user=cls.other_user, first_name="Other", last_name="Learner",
            class_name="11", section="B", enrollment_date=date(2025, 8, 1),
        )
        TeacherClassAccess.objects.create(teacher=cls.teacher, class_name="10", section="A")
        math = Subject.objects.create(code="MATH", name="Mathematics")
        english = Subject.objects.create(code="ENG", name="English")
        cls._record(cls.student, math, 80, "A", 90)
        cls._record(cls.student, english, 40, "F", 60)
        cls._record(cls.other_student, math, 60, "C", 80)

    @classmethod
    def _record(cls, student, subject, marks, grade, attendance):
        record = AcademicRecord.objects.create(
            student=student, subject=subject, academic_year="2025-2026", term=AcademicRecord.Term.ANNUAL
        )
        Result.objects.create(academic_record=record, marks_obtained=marks, max_marks=100, grade=grade)
        Attendance.objects.create(academic_record=record, percentage=attendance)

    def test_visualization_calculations_and_chart_generation(self):
        records = list(AcademicRecord.objects.select_related("student", "subject", "result", "attendance"))
        result = visualization_analytics(records)
        self.assertEqual(result["summary"]["mean"], 60.0)
        self.assertEqual(result["summary"]["attendance_mean"], 76.67)
        self.assertEqual(result["pass_fail"], {"pass": 2, "fail": 1})
        self.assertEqual(result["student_count"], 2)
        self.assertEqual(set(result["chart_images"]), {"subjects", "attendance", "grades", "scatter", "pass_fail"})
        self.assertTrue(all(image.startswith("data:image/png;base64,") for image in result["chart_images"].values()))

    def test_admin_filters_student_class_subject_and_period(self):
        self.client.force_login(self.admin)
        response = self.client.get(
            reverse("academics:dashboard"),
            {"class_name": "10", "section": "A", "subject": "ENG", "academic_year": "2025-2026", "term": "ANNUAL"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual([row["student_id"] for row in response.context["rows"]], ["VIS-001"])
        self.assertEqual(response.context["summary"]["mean"], 40.0)

    def test_teacher_cannot_expand_scope_with_student_filter(self):
        self.client.force_login(self.teacher)
        response = self.client.get(reverse("academics:dashboard"), {"student": "VIS-002"})
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context["summary"])
        options = {student.student_id for student in response.context["student_options"]}
        self.assertEqual(options, {"VIS-001"})

    def test_student_dashboard_ignores_scope_expansion_filters(self):
        self.client.force_login(self.student_user)
        response = self.client.get(
            reverse("academics:dashboard"), {"student": "VIS-002", "class_name": "11", "section": "B"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual({row["student_id"] for row in response.context["rows"]}, {"VIS-001"})
        self.assertFalse(response.context["show_scope_filters"])

    def test_empty_authorized_dataset_has_clear_empty_state(self):
        self.client.force_login(self.empty_teacher)
        response = self.client.get(reverse("academics:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context["summary"])
        self.assertEqual(response.context["chart_images"], {})
        self.assertContains(response, "No data for these filters")

    def test_dashboard_requires_authentication(self):
        response = self.client.get(reverse("academics:dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)
