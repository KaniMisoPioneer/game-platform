from django.urls import path

from . import views

app_name = "game"

urlpatterns = [
    path("matches/", views.match_list_view, name="match_list"),
    path(
        "matches/<int:match_id>/",
        views.match_detail_view,
        name="match_detail"
    ),
    path("matchmaking/", views.matchmaking_view, name="matchmaking"),
    path(
        "admin/seasons/",
        views.admin_seasons_view,
        name="admin_seasons",
    ),
    path(
        "admin/seasons/<int:season_id>/status/",
        views.change_season_status_view,
        name="change_season_status",
    ),
]
