from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from accounts.permissions import role_required
from backup.models import BackupRecord
from backup.services.backup_service import create_backup


@login_required
@role_required("ADMINISTRATOR")
def backup_dashboard_view(request):
    records = BackupRecord.objects.all()[:50]

    return render(
        request,
        "backup/dashboard.html",
        {"records": records},
    )


@login_required
@role_required("ADMINISTRATOR")
@require_POST
def create_backup_view(request):
    try:
        record = create_backup("MANUAL")
        messages.success(
            request,
            f"Резервная копия успешно создана: {record.file_path}",
        )
    except Exception:
        messages.error(
            request,
            "Не удалось создать резервную копию. Подробности доступны в журнале.",
        )

    return redirect("backup:dashboard")
