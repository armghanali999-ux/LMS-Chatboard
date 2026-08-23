from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from django.test import TestCase, override_settings
from django.urls import reverse

from academics.models import AcademicRecord, Attendance, Result, Subject
from academics.services import performance_statistics
from accounts.models import User
from chatbot.models import TeacherClassAccess
from predictions.services import train_models
from students.models import StudentProfile


class ReportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(username="reportadmin", password="SafePass123!")
        cls.teacher = User.objects.create_user(username="reportteacher", password="SafePass123!", role=User.Role.TEACHER)
        cls.student_user = User.objects.create_user(username="reportstudent", password="SafePass123!", role=User.Role.STUDENT)
        cls.other_user = User.objects.create_user(username="reportother", password="SafePass123!", role=User.Role.STUDENT)
        cls.empty_user = User.objects.create_user(username="reportempty", password="SafePass123!", role=User.Role.STUDENT)
        cls.student = StudentProfile.objects.create(
            student_id="RPT-001", user=cls.student_user, first_name="Report", last_name="Student",
            class_name="10", section="A", enrollment_date=date(2025, 8, 1), email="report@example.com",
        )
        cls.other = StudentProfile.objects.create(
            student_id="RPT-002", user=cls.other_user, first_name="Private", last_name="Student",
            class_name="11", section="B", enrollment_date=date(2025, 8, 1),
        )
        cls.empty = StudentProfile.objects.create(
            student_id="RPT-003", user=cls.empty_user, first_name="Empty", last_name="Student",
            class_name="10", section="A", enrollment_date=date(2025, 8, 1),
        )
        TeacherClassAccess.objects.create(teacher=cls.teacher, class_name="10", section="A")
        scores = ((42, 58), (48, 65), (55, 74), (68, 80), (78, 89), (91, 96))
        for index, (first_score, second_score) in enumerate(scores, start=1):
            subject = Subject.objects.create(code=f"R{index}", name=f"Report Subject {index}")
            cls._record(cls.student, subject, first_score, 45 + index * 7)
            cls._record(cls.other, subject, second_score, 52 + index * 7)

    @classmethod
    def _record(cls, student, subject, score, attendance):
        record = AcademicRecord.objects.create(
            student=student, subject=subject, academic_year="2025-2026", term=AcademicRecord.Term.ANNUAL
        )
        grade = "A+" if score >= 90 else "A" if score >= 80 else "B" if score >= 70 else "C" if score >= 60 else "D" if score >= 50 else "F"
        Result.objects.create(academic_record=record, marks_obtained=score, max_marks=100, grade=grade)
        Attendance.objects.create(academic_record=record, percentage=attendance)

    def setUp(self):
        self.temporary_directory = TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.setting_override = override_settings(ML_ARTIFACT_DIR=Path(self.temporary_directory.name))
        self.setting_override.enable()
        self.addCleanup(self.setting_override.disable)

    def test_anonymous_report_pages_redirect_to_login(self):
        for url in (
            reverse("reports:index"),
            reverse("reports:student", args=[self.student.pk]),
            reverse("reports:class"),
            reverse("reports:predictions"),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response.url.startswith(reverse("login")))

    def test_student_can_view_only_own_individual_report(self):
        self.client.force_login(self.student_user)
        response = self.client.get(reverse("reports:student", args=[self.student.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Report Student")
        self.assertContains(response, "Academic records")
        self.assertContains(response, "Print report")
        self.assertContains(response, "data:image/png;base64,", count=2)
        self.assertEqual(
            response.context["summary"],
            performance_statistics(list(AcademicRecord.objects.filter(student=self.student).select_related("student", "subject", "result", "attendance")))["summary"],
        )
        self.assertEqual(self.client.get(reverse("reports:student", args=[self.other.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("reports:class")).status_code, 403)

    def test_teacher_class_report_and_filters_are_authorized(self):
        self.client.force_login(self.teacher)
        response = self.client.get(reverse("reports:class"), {"subject": "R1", "academic_year": "2025-2026", "term": "ANNUAL"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual({row["student_id"] for row in response.context["rows"]}, {"RPT-001"})
        self.assertNotContains(response, "Private Student")
        self.assertEqual(self.client.get(reverse("reports:student", args=[self.other.pk])).status_code, 404)

    def test_admin_can_filter_class_report_across_all_students(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("reports:class"), {"class_name": "11", "section": "B"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual({row["student_id"] for row in response.context["rows"]}, {"RPT-002"})
        self.assertContains(response, "Class charts")
        self.assertContains(response, "data:image/png;base64,", count=4)

    def test_prediction_report_filters_and_role_isolation(self):
        train_models(self.admin)
        self.client.force_login(self.teacher)
        response = self.client.get(reverse("reports:predictions"), {"student": "RPT-002"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["predictions"], [])

        response = self.client.get(reverse("reports:predictions"), {"student": "RPT-001", "subject": "R1"})
        self.assertEqual(len(response.context["predictions"]), 1)
        self.assertContains(response, "Predictions are estimates")
        self.assertContains(response, "data:image/png;base64,")

        self.client.force_login(self.student_user)
        response = self.client.get(reverse("reports:predictions"), {"student": "RPT-002"})
        self.assertEqual({item["student_id"] for item in response.context["predictions"]}, {"RPT-001"})

    def test_empty_data_and_missing_prediction_model_are_clear(self):
        self.client.force_login(self.empty_user)
        response = self.client.get(reverse("reports:student", args=[self.empty.pk]))
        self.assertContains(response, "No academic data")
        self.assertContains(response, "No trained prediction model is available")
        response = self.client.get(reverse("reports:predictions"))
        self.assertContains(response, "Predictions unavailable")
        self.assertContains(response, "No trained prediction model is available")
