from django.db import models


class BackupRecord(models.Model):

    class Status(models.TextChoices):
        RUNNING = "RUNNING", "Выполняется"
        SUCCESS = "SUCCESS", "Успешно"
        FAILED = "FAILED", "Ошибка"

    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.RUNNING,
    )

    file_path = models.CharField(max_length=500, blank=True)
    file_size = models.BigIntegerField(null=True, blank=True)
    file_deleted = models.BooleanField(default=False)
    remote_uploaded = models.BooleanField(default=False)
    remote_path = models.CharField(max_length=500, blank=True)
    remote_error = models.TextField(blank=True)

    backup_type = models.CharField(
        max_length=10,
        choices=[
            ("MANUAL", "Ручная"),
            ("AUTO", "Автоматическая"),
        ],
    )

    error_message = models.TextField(blank=True)

    class Meta:
        db_table = "backup_record"
        ordering = ["-started_at"]

    def __str__(self):
        return f"{self.backup_type}: {self.status} ({self.started_at})"