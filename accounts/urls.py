from django.urls import path
from django.contrib.auth import views as auth_views

from . import views
from .models import Player

app_name = "accounts"

urlpatterns = [
    path("register/", views.register_view, name="register"),
    path("login/", auth_views.LoginView.as_view(
        template_name="accounts/login.html"
    ), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("", views.home_view, name="home"),
    path(
        "password-change/",
        auth_views.PasswordChangeView.as_view(
            template_name="accounts/password_change.html",
            success_url="/accounts/password-change/done/"
        ),
        name="password_change"
    ),
    path(
        "password-change/done/",
        auth_views.PasswordChangeDoneView.as_view(
            template_name="accounts/password_change_done.html"
        ),
        name="password_change_done"
    ),
    path("profile/", views.my_profile_view, name="my_profile"),
    path(
        "players/<int:player_id>/",
        views.player_profile_view,
        name="player_profile"
    ),
    path(
        "players/<int:player_id>/block/",
        views.block_player_view,
        name="block_player"
    ),
    path(
        "players/<int:player_id>/assign-role/",
        views.assign_role_view,
        name="assign_role"
    ),
    path(
        "admin/",
        views.admin_dashboard_view,
        name="admin_dashboard"
    ),
    path("admin/players/", views.admin_players_view, name="admin_players"),
    path(
        "admin/players/<int:player_id>/role/",
        views.manage_player_role_view,
        name="manage_player_role"
    ),
]