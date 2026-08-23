from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from accounts.models import User


class TeacherClassAccess(models.Model):
    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="chatbot_class_access",
        on_delete=models.CASCADE,
        limit_choices_to={"role": User.Role.TEACHER},
    )
    class_name = models.CharField("class", max_length=100)
    section = models.CharField(max_length=50, blank=True, help_text="Leave blank to allow every section.")

    class Meta:
        ordering = ["teacher__username", "class_name", "section"]
        constraints = [
            models.UniqueConstraint(
                fields=["teacher", "class_name", "section"], name="unique_teacher_chatbot_scope"
            )
        ]

    def clean(self):
        if self.teacher_id and self.teacher.effective_role != User.Role.TEACHER:
            raise ValidationError({"teacher": "Select a Teacher account."})

    def __str__(self):
        scope = f"{self.class_name}/{self.section}" if self.section else self.class_name
        return f"{self.teacher} — {scope}"


class Conversation(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="chat_conversations", on_delete=models.CASCADE)
    title = models.CharField(max_length=80, default="New conversation")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]


class ChatMessage(models.Model):
    class Role(models.TextChoices):
        USER = "USER", "You"
        ASSISTANT = "ASSISTANT", "Assistant"

    conversation = models.ForeignKey(Conversation, related_name="messages", on_delete=models.CASCADE)
    role = models.CharField(max_length=20, choices=Role.choices)
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
