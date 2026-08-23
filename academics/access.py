from django.db.models import Q

from accounts.models import User
from chatbot.models import TeacherClassAccess
from students.models import StudentProfile


def authorized_students(user):
    """Return only the student profiles the authenticated user may access."""
    students = StudentProfile.objects.select_related("user")
    if not user.is_authenticated:
        return students.none()
    if user.effective_role == User.Role.ADMIN:
        return students
    if user.effective_role == User.Role.STUDENT:
        return students.filter(user=user)
    if user.effective_role == User.Role.TEACHER:
        scope = Q(pk__in=[])
        for access in TeacherClassAccess.objects.filter(teacher=user):
            rule = Q(class_name__iexact=access.class_name)
            if access.section:
                rule &= Q(section__iexact=access.section)
            scope |= rule
        return students.filter(scope).distinct()
    return students.none()
