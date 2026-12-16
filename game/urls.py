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
]
