from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import render, redirect
from django.contrib.auth.decorators import user_passes_test
from django.views.decorators.http import require_POST
from django.shortcuts import get_object_or_404

from django.db.models import F, Q

from .models import Player, PlayerRole, Role
from .forms import PlayerRegistrationForm
from .permissions import role_required

from decimal import Decimal

from accounts.models import PlayerProfile
from game.models import (
    Season,
    PlayerSeasonStats,
    RankTier,
    Match,
    MatchParticipant,
)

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


@login_required
def my_profile_view(request):
    return redirect(
        "accounts:player_profile",
        player_id=request.user.player_id
    )


def player_profile_view(request, player_id):
    player = get_object_or_404(Player, player_id=player_id)
    profile = PlayerProfile.objects.filter(player=player).first()

    display_name = (
        profile.display_name if profile else player.username
    )

    season = Season.objects.filter(
        status=Season.Status.ACTIVE
    ).first()

    season_stats = None
    conservative_rating = None
    rank = None

    if season:
        season_stats = PlayerSeasonStats.objects.filter(
            player=player,
            season=season
        ).first()

        if season_stats:
            conservative_rating = (
                season_stats.rating_mu
                - Decimal("3") * season_stats.rating_sigma
            )

            rank = RankTier.objects.filter(
                min_rating__lte=conservative_rating
            ).filter(
                Q(max_rating__isnull=True)
                | Q(max_rating__gte=conservative_rating)
            ).order_by("-rank_order").first()

    completed = MatchParticipant.objects.filter(
        player=player,
        match__status=Match.Status.COMPLETED
    )

    total_matches = completed.count()

    wins = completed.filter(
        match__winner_side=F("side_number")
    ).count()

    draws = completed.filter(
        match__winner_side__isnull=True
    ).count()

    losses = total_matches - wins - draws

    win_rate = (
        round(wins / total_matches * 100, 1)
        if total_matches else 0
    )

    recent_matches = list(
        completed.select_related(
            "match",
            "match__season",
            "match__region"
        ).order_by("-match__ended_at")[:10]
    )

    for participation in recent_matches:
        match = participation.match

        if match.winner_side is None:
            participation.result = "Ничья"
        elif match.winner_side == participation.side_number:
            participation.result = "Победа"
        else:
            participation.result = "Поражение"

        if (
            participation.rating_mu_before is not None
            and participation.rating_mu_after is not None
        ):
            participation.rating_change = (
                participation.rating_mu_after
                - participation.rating_mu_before
            )
        else:
            participation.rating_change = None

    return render(
        request,
        "accounts/profile.html",
        {
            "player": player,
            "profile": profile,
            "display_name": display_name,
            "season": season,
            "season_stats": season_stats,
            "conservative_rating": conservative_rating,
            "rank": rank,
            "total_matches": total_matches,
            "wins": wins,
            "losses": losses,
            "draws": draws,
            "win_rate": win_rate,
            "recent_matches": recent_matches,
            "is_own_profile": (
                request.user.is_authenticated
                and request.user.pk == player.pk
            ),
        }
    )
