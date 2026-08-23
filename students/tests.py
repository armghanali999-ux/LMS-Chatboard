from datetime import date

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from accounts.models import User

from .forms import StudentProfileForm
from .models import StudentProfile


class StudentManagementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.password = "SafeTestPass123!"
        cls.admin = User.objects.create_superuser(
            username="phase2admin", email="admin@example.com", password=cls.password
        )
        cls.teacher = User.objects.create_user(
            username="phase2teacher", password=cls.password, role=User.Role.TEACHER
        )
        cls.student_user = User.objects.create_user(
            username="rowan", password=cls.password, role=User.Role.STUDENT
        )
        cls.other_student_user = User.objects.create_user(
            username="olivia", password=cls.password, role=User.Role.STUDENT
        )
        cls.student = StudentProfile.objects.create(
            student_id="STU-001",
            user=cls.student_user,
            first_name="Rowan",
            last_name="Khan",
            class_name="10",
            section="A",
            enrollment_date=date(2025, 8, 1),
            email="rowan@example.com",
        )
        cls.other_student = StudentProfile.objects.create(
            student_id="STU-002",
            user=cls.other_student_user,
            first_name="Olivia",
            last_name="Ahmed",
            class_name="11",
            section="B",
            enrollment_date=date(2024, 8, 1),
            enrollment_status=StudentProfile.EnrollmentStatus.INACTIVE,
            email="olivia@example.com",
        )

    def profile_data(self, user, student_id="STU-100", **overrides):
        data = {
            "student_id": student_id,
            "user": user.pk,
            "first_name": "New",
            "last_name": "Student",
            "date_of_birth": "2010-05-04",
            "class_name": "9",
            "section": "C",
            "enrollment_date": "2026-08-01",
            "enrollment_status": StudentProfile.EnrollmentStatus.ACTIVE,
            "email": "new@example.com",
            "phone": "03001234567",
            "guardian_name": "Test Guardian",
            "guardian_phone": "03007654321",
            "address": "Test address",
        }
        data.update(overrides)
        return data

    def test_admin_can_create_view_update_and_delete_student(self):
        account = User.objects.create_user(username="newstudent", role=User.Role.STUDENT)
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("students:create"),
            self.profile_data(account, student_id="stu-100"),
        )
        created = StudentProfile.objects.get(user=account)
        self.assertEqual(created.student_id, "STU-100")
        self.assertRedirects(response, reverse("students:detail", args=[created.pk]))
        self.assertContains(self.client.get(reverse("students:detail", args=[created.pk])), "New Student")

        update_data = self.profile_data(
            account,
            student_id="STU-100",
            first_name="Updated",
            class_name="10",
        )
        response = self.client.post(reverse("students:update", args=[created.pk]), update_data)
        self.assertRedirects(response, reverse("students:detail", args=[created.pk]))
        created.refresh_from_db()
        self.assertEqual(created.first_name, "Updated")
        self.assertEqual(created.class_name, "10")

        response = self.client.get(reverse("students:delete", args=[created.pk]))
        self.assertContains(response, "Confirm delete")
        response = self.client.post(reverse("students:delete", args=[created.pk]))
        self.assertRedirects(response, reverse("students:list"))
        self.assertFalse(StudentProfile.objects.filter(pk=created.pk).exists())
        self.assertTrue(User.objects.filter(pk=account.pk).exists())

    def test_teacher_can_list_add_and_edit_but_cannot_delete(self):
        account = User.objects.create_user(username="teachercreated", role=User.Role.STUDENT)
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(reverse("students:list")).status_code, 200)
        self.assertEqual(self.client.get(reverse("students:create")).status_code, 200)
        self.assertEqual(
            self.client.get(reverse("students:update", args=[self.student.pk])).status_code,
            200,
        )

        response = self.client.post(
            reverse("students:create"), self.profile_data(account, "STU-200")
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(StudentProfile.objects.filter(student_id="STU-200").exists())

        response = self.client.get(reverse("students:delete", args=[self.student.pk]))
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, "Access denied", status_code=403)

    def test_student_can_view_only_own_profile(self):
        self.client.force_login(self.student_user)
        response = self.client.get(reverse("students:my_profile"))
        self.assertRedirects(response, reverse("students:detail", args=[self.student.pk]))
        self.assertContains(
            self.client.get(reverse("students:detail", args=[self.student.pk])),
            "Rowan Khan",
        )
        response = self.client.get(reverse("students:detail", args=[self.other_student.pk]))
        self.assertEqual(response.status_code, 403)

    def test_student_cannot_access_management_urls(self):
        self.client.force_login(self.student_user)
        protected_urls = [
            reverse("students:list"),
            reverse("students:create"),
            reverse("students:update", args=[self.student.pk]),
            reverse("students:delete", args=[self.student.pk]),
        ]
        for url in protected_urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 403)

    def test_unauthenticated_access_redirects_to_login(self):
        for url in (
            reverse("students:list"),
            reverse("students:detail", args=[self.student.pk]),
            reverse("students:create"),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response.url.startswith(reverse("login")))

    def test_duplicate_student_id_is_rejected_case_insensitively(self):
        account = User.objects.create_user(username="duplicate", role=User.Role.STUDENT)
        form = StudentProfileForm(data=self.profile_data(account, "stu-001"))
        self.assertFalse(form.is_valid())
        self.assertIn("student_id", form.errors)
        self.assertIn("already exists", form.errors["student_id"][0])

        with self.assertRaises(IntegrityError), transaction.atomic():
            StudentProfile.objects.create(
                student_id="stu-001",
                user=account,
                first_name="Duplicate",
                last_name="Record",
                class_name="9",
                section="A",
                enrollment_date=date(2026, 8, 1),
            )

    def test_non_student_account_cannot_own_profile(self):
        profile = StudentProfile(
            student_id="STU-300",
            user=self.teacher,
            first_name="Invalid",
            last_name="Owner",
            class_name="9",
            section="A",
            enrollment_date=date(2026, 8, 1),
        )
        with self.assertRaises(ValidationError):
            profile.full_clean()

    def test_search_and_filters_return_matching_students(self):
        self.client.force_login(self.teacher)

        response = self.client.get(reverse("students:list"), {"q": "olivia"})
        self.assertContains(response, "Olivia Ahmed")
        self.assertNotContains(response, "Rowan Khan")

        response = self.client.get(reverse("students:list"), {"class": "10"})
        self.assertContains(response, "Rowan Khan")
        self.assertNotContains(response, "Olivia Ahmed")

        response = self.client.get(
            reverse("students:list"),
            {"status": StudentProfile.EnrollmentStatus.INACTIVE},
        )
        self.assertContains(response, "Olivia Ahmed")
        self.assertNotContains(response, "Rowan Khan")

    def test_student_list_is_paginated(self):
        for index in range(3, 12):
            account = User.objects.create_user(
                username=f"page-student-{index}", role=User.Role.STUDENT
            )
            StudentProfile.objects.create(
                student_id=f"STU-{index:03d}",
                user=account,
                first_name="Page",
                last_name=str(index),
                class_name="8",
                section="A",
                enrollment_date=date(2026, 8, 1),
            )

        self.client.force_login(self.admin)
        first_page = self.client.get(reverse("students:list"))
        second_page = self.client.get(reverse("students:list"), {"page": 2})
        self.assertEqual(len(first_page.context["page_obj"]), 10)
        self.assertEqual(len(second_page.context["page_obj"]), 1)
