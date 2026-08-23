from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction

from academics.models import AcademicRecord, Attendance, Result, Subject
from chatbot.models import TeacherClassAccess
from students.models import StudentProfile


DEMO_PASSWORD = "DemoPass123!"


class Command(BaseCommand):
    help = "Create idempotent demo Teacher and Student accounts with academic data."

    @transaction.atomic
    def handle(self, *args, **options):
        User = get_user_model()

        teachers = (
            ("demo_teacher1", "Ayesha", "Khan", "10", "A"),
            ("demo_teacher2", "Bilal", "Ahmed", "10", "B"),
            ("demo_teacher3", "Sana", "Iqbal", "11", "A"),
        )
        for username, first_name, last_name, class_name, section in teachers:
            user, _ = User.objects.update_or_create(
                username=username,
                defaults={
                    "first_name": first_name,
                    "last_name": last_name,
                    "email": f"{username}@example.test",
                    "role": User.Role.TEACHER,
                    "is_active": True,
                    "is_staff": False,
                    "is_superuser": False,
                },
            )
            user.set_password(DEMO_PASSWORD)
            user.save(update_fields=["password"])
            TeacherClassAccess.objects.update_or_create(
                teacher=user,
                class_name=class_name,
                section=section,
            )

        students = (
            {
                "username": "demo_student1", "student_id": "STD-001", "first_name": "Ali",
                "last_name": "Raza", "class_name": "10", "section": "A",
                "dob": date(2009, 3, 14), "phone": "0300-1000001", "guardian": "Imran Raza",
                "guardian_phone": "0300-2000001", "scores": (88, 81, 92), "attendance": (94, 91, 96),
            },
            {
                "username": "demo_student2", "student_id": "STD-002", "first_name": "Fatima",
                "last_name": "Noor", "class_name": "10", "section": "A",
                "dob": date(2009, 7, 22), "phone": "0300-1000002", "guardian": "Usman Noor",
                "guardian_phone": "0300-2000002", "scores": (48, 86, 79), "attendance": (68, 90, 89),
            },
            {
                "username": "demo_student3", "student_id": "STD-003", "first_name": "Hamza",
                "last_name": "Malik", "class_name": "10", "section": "B",
                "dob": date(2008, 11, 5), "phone": "0300-1000003", "guardian": "Tariq Malik",
                "guardian_phone": "0300-2000003", "scores": (43, 59, 71), "attendance": (58, 70, 80),
            },
            {
                "username": "demo_student4", "student_id": "STD-004", "first_name": "Zainab",
                "last_name": "Siddiqui", "class_name": "11", "section": "A",
                "dob": date(2008, 1, 19), "phone": "0300-1000004", "guardian": "Asad Siddiqui",
                "guardian_phone": "0300-2000004", "scores": (95, 90, 87), "attendance": (98, 95, 93),
            },
        )
        subjects = tuple(
            Subject.objects.update_or_create(code=code, defaults={"name": name})[0]
            for code, name in (("MATH", "Mathematics"), ("ENG", "English"), ("CS", "Computer Science"))
        )

        for item in students:
            user, _ = User.objects.update_or_create(
                username=item["username"],
                defaults={
                    "first_name": item["first_name"],
                    "last_name": item["last_name"],
                    "email": f'{item["username"]}@example.test',
                    "role": User.Role.STUDENT,
                    "is_active": True,
                    "is_staff": False,
                    "is_superuser": False,
                },
            )
            user.set_password(DEMO_PASSWORD)
            user.save(update_fields=["password"])
            profile, _ = StudentProfile.objects.update_or_create(
                student_id=item["student_id"],
                defaults={
                    "user": user,
                    "first_name": item["first_name"],
                    "last_name": item["last_name"],
                    "date_of_birth": item["dob"],
                    "class_name": item["class_name"],
                    "section": item["section"],
                    "enrollment_date": date(2025, 8, 1),
                    "enrollment_status": StudentProfile.EnrollmentStatus.ACTIVE,
                    "email": user.email,
                    "phone": item["phone"],
                    "guardian_name": item["guardian"],
                    "guardian_phone": item["guardian_phone"],
                    "address": "Bahawalpur, Punjab",
                },
            )
            for subject, score, attendance_value in zip(subjects, item["scores"], item["attendance"]):
                record, _ = AcademicRecord.objects.update_or_create(
                    student=profile,
                    subject=subject,
                    academic_year="2025-2026",
                    term=AcademicRecord.Term.ANNUAL,
                )
                Result.objects.update_or_create(
                    academic_record=record,
                    defaults={
                        "marks_obtained": Decimal(score),
                        "max_marks": Decimal(100),
                        "grade": self._grade(score),
                    },
                )
                Attendance.objects.update_or_create(
                    academic_record=record,
                    defaults={"percentage": Decimal(attendance_value)},
                )

        self.stdout.write(self.style.SUCCESS("Demo data ready: 3 teachers, 4 students, and 12 academic records."))
        self.stdout.write(f"All demo accounts use password: {DEMO_PASSWORD}")

    @staticmethod
    def _grade(score):
        if score >= 90:
            return Result.Grade.A_PLUS
        if score >= 80:
            return Result.Grade.A
        if score >= 70:
            return Result.Grade.B
        if score >= 60:
            return Result.Grade.C
        if score >= 50:
            return Result.Grade.D
        return Result.Grade.F
