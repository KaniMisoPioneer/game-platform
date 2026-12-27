from django.urls import path

from backup import views

app_name = "backup"

urlpatterns = [
    path("", views.backup_dashboard_view, name="dashboard"),
    path("create/", views.create_backup_view, name="create"),
]
