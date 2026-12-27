from django.contrib import admin

from .models import BackupRecord


@admin.register(BackupRecord)
class BackupRecordAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "backup_type",
        "status",
        "started_at",
        "finished_at",
        "file_size",
        "file_deleted",
    )

    list_filter = ("status", "backup_type", "file_deleted")

    readonly_fields = (
        "started_at",
        "finished_at",
        "status",
        "file_path",
        "file_size",
        "file_deleted",
        "error_message",
    )