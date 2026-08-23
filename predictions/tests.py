from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.exceptions import PermissionDenied
from django.test import TestCase, override_settings
from django.urls import reverse

from academics.models import AcademicRecord, Attendance, Result, Subject
from accounts.models import User
from chatbot.models import TeacherClassAccess
from chatbot.services import answer_question
from students.models import StudentProfile

from .models import ModelTrainingRun
from .services import (
    FEATURES,
    InsufficientTrainingData,
    InvalidModelArtifact,
    ModelUnavailable,
    load_latest_models,
    predictions_for_user,
    records_frame,
    train_models,
)


class PredictionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(username="mladmin", password="SafePass123!")
        cls.teacher = User.objects.create_user(username="mlteacher", password="SafePass123!", role=User.Role.TEACHER)
        cls.student_user = User.objects.create_user(username="mlstudent", password="SafePass123!", role=User.Role.STUDENT)
        cls.other_user = User.objects.create_user(username="mlother", password="SafePass123!", role=User.Role.STUDENT)
        cls.student = StudentProfile.objects.create(
            student_id="ML-001", user=cls.student_user, first_name="Model", last_name="Student",
            class_name="10", section="A", enrollment_date=date(2025, 8, 1),
        )
        cls.other = StudentProfile.objects.create(
            student_id="ML-002", user=cls.other_user, first_name="Other", last_name="Student",
            class_name="11", section="B", enrollment_date=date(2025, 8, 1),
        )
        TeacherClassAccess.objects.create(teacher=cls.teacher, class_name="10", section="A")
        scores = ((42, 58), (48, 65), (55, 74), (68, 80), (78, 89), (91, 96))
        for index, (first_score, second_score) in enumerate(scores, start=1):
            subject = Subject.objects.create(code=f"SUB{index}", name=f"Subject {index}")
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

    def test_preprocessing_features_exclude_identity_marks_and_grade(self):
        records = AcademicRecord.objects.select_related("student", "subject", "result", "attendance")
        frame = records_frame(list(records))
        self.assertEqual(len(frame), 12)
        self.assertEqual(FEATURES, ["attendance", "subject_code", "academic_year", "term", "class_name", "section"])
        self.assertNotIn("student_id", FEATURES)
        self.assertNotIn("target_marks", FEATURES)
        self.assertNotIn("grade", FEATURES)

    def test_training_evaluation_saved_loading_and_predictions(self):
        run = train_models(self.admin)
        self.assertEqual(run.record_count, 12)
        self.assertEqual(run.train_count + run.test_count, 12)
        self.assertIn("accuracy", run.classification_metrics)
        self.assertIn("roc_auc", run.classification_metrics)
        self.assertIn("mae", run.regression_metrics)
        self.assertIn("rmse", run.regression_metrics)
        self.assertIn("r2", run.regression_metrics)
        self.assertTrue((Path(self.temporary_directory.name) / run.artifact_filename).is_file())
        loaded_run, bundle = load_latest_models()
        self.assertEqual(loaded_run, run)
        self.assertEqual(bundle["version"], run.version)
        _, predictions = predictions_for_user(self.student_user)
        self.assertEqual({item["student_id"] for item in predictions}, {"ML-001"})
        self.assertTrue(all(0 <= item["expected_marks"] <= 100 for item in predictions))
        self.assertTrue(all(0 <= item["pass_probability"] <= 100 for item in predictions))

    def test_training_is_reproducible(self):
        first = train_models(self.admin)
        second = train_models(self.admin)
        self.assertEqual(first.classification_metrics, second.classification_metrics)
        self.assertEqual(first.regression_metrics, second.regression_metrics)
        self.assertEqual(first.data_hash, second.data_hash)

    @override_settings(ML_MIN_TRAINING_RECORDS=50)
    def test_insufficient_data_does_not_save_model(self):
        with self.assertRaises(InsufficientTrainingData):
            train_models(self.admin)
        self.assertFalse(ModelTrainingRun.objects.exists())
        self.assertEqual(list(Path(self.temporary_directory.name).iterdir()), [])

    def test_missing_and_invalid_artifacts_are_handled(self):
        with self.assertRaises(ModelUnavailable):
            load_latest_models()
        run = train_models(self.admin)
        path = Path(self.temporary_directory.name) / run.artifact_filename
        path.write_bytes(b"not a trusted model artifact")
        with self.assertRaises(InvalidModelArtifact):
            load_latest_models()

    def test_training_permission_is_admin_only(self):
        with self.assertRaises(PermissionDenied):
            train_models(self.teacher)
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.post(reverse("predictions:train")).status_code, 403)

    def test_prediction_pages_enforce_role_scope_and_filters(self):
        train_models(self.admin)
        self.client.force_login(self.teacher)
        response = self.client.get(reverse("predictions:dashboard"), {"student": "ML-002"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["predictions"], [])
        self.assertEqual({item.student_id for item in response.context["student_options"]}, {"ML-001"})

        self.client.force_login(self.student_user)
        response = self.client.get(reverse("predictions:dashboard"), {"student": "ML-002"})
        self.assertEqual({item["student_id"] for item in response.context["predictions"]}, {"ML-001"})
        self.assertFalse(response.context["show_metrics"])

        self.client.force_login(self.admin)
        response = self.client.get(reverse("predictions:dashboard"))
        self.assertEqual({item["student_id"] for item in response.context["predictions"]}, {"ML-001", "ML-002"})
        self.assertTrue(response.context["show_metrics"])

    def test_chatbot_uses_controlled_prediction_without_ai_provider(self):
        train_models(self.admin)
        with patch("chatbot.services.call_ai") as provider:
            answer = answer_question(self.student_user, "Predict my future score", [])
        self.assertIn("estimates average marks", answer)
        self.assertIn("not a guaranteed outcome", answer)
        provider.assert_not_called()

    def test_dashboard_requires_login_and_shows_missing_model_state(self):
        response = self.client.get(reverse("predictions:dashboard"))
        self.assertEqual(response.status_code, 302)
        self.client.force_login(self.student_user)
        response = self.client.get(reverse("predictions:dashboard"))
        self.assertContains(response, "No trained prediction model is available")
