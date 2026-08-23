from django.test import TestCase
from django.urls import reverse

from students.models import StudentProfile

from .models import User


class AuthenticationAndRoleAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.password = "SafeTestPass123!"
        cls.admin = User.objects.create_superuser(
            username="admin", email="admin@example.com", password=cls.password
        )
        cls.teacher = User.objects.create_user(
            username="teacher", password=cls.password, role=User.Role.TEACHER
        )
        cls.student = User.objects.create_user(
            username="student", password=cls.password, role=User.Role.STUDENT
        )

    def test_anonymous_dashboard_access_redirects_to_login(self):
        response = self.client.get(reverse("teacher_dashboard"))
        self.assertRedirects(
            response,
            f"{reverse('login')}?next={reverse('teacher_dashboard')}",
        )

    def test_each_role_logs_in_and_is_redirected_to_its_dashboard(self):
        cases = [
            ("admin", "admin_dashboard", "Admin"),
            ("teacher", "teacher_dashboard", "Teacher"),
            ("student", "student_dashboard", "Student"),
        ]
        for username, dashboard, label in cases:
            with self.subTest(role=username):
                self.client.logout()
                response = self.client.post(
                    reverse("login"),
                    {"username": username, "password": self.password},
                )
                self.assertRedirects(
                    response,
                    reverse("dashboard_redirect"),
                    fetch_redirect_response=False,
                )
                response = self.client.get(reverse("dashboard_redirect"))
                self.assertRedirects(response, reverse(dashboard))
                response = self.client.get(reverse(dashboard))
                self.assertContains(response, f"{label} Dashboard")
                response = self.client.post(reverse("logout"))
                self.assertRedirects(response, reverse("home"))
                self.assertNotIn("_auth_user_id", self.client.session)

    def test_invalid_credentials_show_clear_error(self):
        response = self.client.post(
            reverse("login"),
            {"username": "student", "password": "incorrect"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Please enter a correct username and password")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_authenticated_roles_cannot_open_other_dashboards(self):
        cases = [
            (self.admin, "teacher_dashboard"),
            (self.teacher, "student_dashboard"),
            (self.student, "admin_dashboard"),
        ]
        for user, forbidden_dashboard in cases:
            with self.subTest(user=user.username, dashboard=forbidden_dashboard):
                self.client.force_login(user)
                response = self.client.get(reverse(forbidden_dashboard))
                self.assertEqual(response.status_code, 403)
                self.assertContains(response, "Access denied", status_code=403)
                self.client.logout()

    def test_logout_ends_session(self):
        self.client.force_login(self.teacher)
        response = self.client.post(reverse("logout"))
        self.assertRedirects(response, reverse("home"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_superuser_can_open_django_admin(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("admin:index"))
        self.assertEqual(response.status_code, 200)


class SignUpTests(TestCase):
    password = "StrongSignupPass123!"

    def signup_data(self, role=User.Role.STUDENT, **overrides):
        data = {
            "role": role,
            "username": "newaccount",
            "first_name": "New",
            "last_name": "Account",
            "email": "new@example.com",
            "student_id": "SIGN-001",
            "class_name": "10",
            "section": "A",
            "date_of_birth": "2010-02-03",
            "phone": "03001234567",
            "password1": self.password,
            "password2": self.password,
        }
        data.update(overrides)
        return data

    def test_student_signup_creates_linked_profile_and_session(self):
        response = self.client.post(reverse("signup"), self.signup_data(student_id="sign-001"))
        self.assertRedirects(response, reverse("dashboard_redirect"), fetch_redirect_response=False)
        user = User.objects.get(username="newaccount")
        self.assertEqual(user.role, User.Role.STUDENT)
        self.assertEqual(user.student_profile.student_id, "SIGN-001")
        self.assertEqual(user.student_profile.class_name, "10")
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_teacher_signup_creates_pending_teacher_without_student_profile(self):
        response = self.client.post(
            reverse("signup"),
            self.signup_data(
                role=User.Role.TEACHER,
                username="newteacher",
                email="teacher-signup@example.com",
                student_id="",
                class_name="",
                section="",
            ),
        )
        self.assertRedirects(response, reverse("login"))
        user = User.objects.get(username="newteacher")
        self.assertEqual(user.role, User.Role.TEACHER)
        self.assertFalse(user.is_active)
        self.assertFalse(StudentProfile.objects.filter(user=user).exists())
        self.assertNotIn("_auth_user_id", self.client.session)

        login_response = self.client.post(
            reverse("login"), {"username": "newteacher", "password": self.password}
        )
        self.assertContains(login_response, "Please enter a correct username and password")

        user.is_active = True
        user.save(update_fields=["is_active"])
        login_response = self.client.post(
            reverse("login"), {"username": "newteacher", "password": self.password}
        )
        self.assertRedirects(login_response, reverse("dashboard_redirect"), fetch_redirect_response=False)

    def test_student_fields_are_required_for_student_signup(self):
        response = self.client.post(
            reverse("signup"),
            self.signup_data(student_id="", class_name="", section=""),
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "This field is required for Student accounts", count=3)
        self.assertFalse(User.objects.filter(username="newaccount").exists())

    def test_duplicate_email_and_student_id_are_rejected(self):
        existing_user = User.objects.create_user(
            username="existing", email="taken@example.com", role=User.Role.STUDENT
        )
        StudentProfile.objects.create(
            student_id="SIGN-001",
            user=existing_user,
            first_name="Existing",
            last_name="Student",
            class_name="9",
            section="B",
            enrollment_date="2025-08-01",
        )
        response = self.client.post(
            reverse("signup"), self.signup_data(email="TAKEN@example.com")
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "account with this email already exists")
        self.assertContains(response, "student with this student ID already exists")

    def test_public_signup_cannot_create_admin(self):
        response = self.client.post(reverse("signup"), self.signup_data(role=User.Role.ADMIN))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Select a valid choice")
        self.assertFalse(User.objects.filter(username="newaccount").exists())
