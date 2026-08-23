from django.contrib import admin

from .models import ModelTrainingRun


@admin.register(ModelTrainingRun)
class ModelTrainingRunAdmin(admin.ModelAdmin):
    list_display = ("version", "trained_by", "record_count", "created_at")
    readonly_fields = (
        "version", "trained_by", "classification_algorithm", "regression_algorithm",
        "record_count", "train_count", "test_count", "features",
        "classification_metrics", "regression_metrics", "data_hash",
        "artifact_filename", "created_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
