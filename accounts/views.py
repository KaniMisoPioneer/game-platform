from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import render, redirect
from django.contrib.auth.decorators import user_passes_test
from django.views.decorators.http import require_POST
from django.shortcuts import get_object_or_404

from .models import Player, PlayerRole, Role
from .forms import PlayerRegistrationForm
from .permissions import role_required


def register_view(request):
    if request.user.is_authenticated:
        return redirect("accounts:home")

    if request.method == "POST":
        form = PlayerRegistrationForm(request.POST)

        if form.is_valid():
            form.save()

            messages.success(
                request,
                "Регистрация прошла успешно. Теперь вы можете войти."
            )

            return redirect("accounts:login")
    else:
        form = PlayerRegistrationForm()

    return render(
        request,
        "accounts/register.html",
        {"form": form}
    )


@login_required
def home_view(request):
    return render(request, "accounts/home.html")


@role_required("ADMINISTRATOR")
@require_POST
def block_player_view(request, player_id):
    player = get_object_or_404(Player, player_id=player_id)

    if player == request.user:
        messages.error(request, "Нельзя заблокировать самого себя.")
    else:
        player.is_blocked = True
        player.save(update_fields=["is_blocked"])

        messages.success(
            request,
            f"Игрок {player.username} заблокирован."
        )

    return redirect("accounts:home")


@role_required("ADMINISTRATOR")
@require_POST
def assign_role_view(request, player_id):
    player = get_object_or_404(Player, player_id=player_id)
    role_name = request.POST.get("role")

    role = get_object_or_404(Role, name=role_name)

    if role_name == "ADMINISTRATOR":
        messages.error(
            request,
            "Назначение роли администратора через этот интерфейс запрещено."
        )
    else:
        PlayerRole.objects.get_or_create(
            player=player,
            role=role
        )

        messages.success(
            request,
            f"Игроку {player.username} назначена роль {role.name}."
        )

    return redirect("accounts:home")