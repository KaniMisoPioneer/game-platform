from django.urls import path

from . import views

app_name = "analytics"

urlpatterns = [
    path("", views.analytics_dashboard_view, name="dashboard"),
    path(
        "refresh/",
        views.refresh_analytics_view,
        name="refresh",
    ),
    path("export/csv/", views.export_csv_view, name="export_csv"),
    path("export/pdf/", views.export_pdf_view, name="export_pdf"),
]
