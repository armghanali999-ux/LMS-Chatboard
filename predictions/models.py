from django.conf import settings
from django.db import models


class ModelTrainingRun(models.Model):
    version = models.CharField(max_length=80, unique=True)
    trained_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="model_training_runs",
    )
    classification_algorithm = models.CharField(max_length=100)
    regression_algorithm = models.CharField(max_length=100)
    record_count = models.PositiveIntegerField()
    train_count = models.PositiveIntegerField()
    test_count = models.PositiveIntegerField()
    features = models.JSONField(default=list)
    classification_metrics = models.JSONField(default=dict)
    regression_metrics = models.JSONField(default=dict)
    data_hash = models.CharField(max_length=64)
    artifact_filename = models.CharField(max_length=150)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return f"Model {self.version}"
