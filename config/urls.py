from django.contrib import admin
from django.urls import path, include
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("accounts.urls")),
    path("game/", include("game.urls")),
    path("analytics/", include("analytics.urls")),
    path("backup/", include("backup.urls")),
]