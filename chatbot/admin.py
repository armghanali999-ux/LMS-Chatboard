from django.contrib import admin

from .models import ChatMessage, Conversation, TeacherClassAccess


@admin.register(TeacherClassAccess)
class TeacherClassAccessAdmin(admin.ModelAdmin):
    list_display = ("teacher", "class_name", "section")
    list_filter = ("class_name", "section")
    search_fields = ("teacher__username", "class_name", "section")


admin.site.register(Conversation)
admin.site.register(ChatMessage)
