from django.contrib import admin

from .models import AcademicRecord, Attendance, ImportBatch, ImportIssue, Result, Subject


admin.site.register(Subject)
admin.site.register(AcademicRecord)
admin.site.register(Result)
admin.site.register(Attendance)
admin.site.register(ImportBatch)
admin.site.register(ImportIssue)
