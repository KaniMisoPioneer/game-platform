from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import render, redirect
from django.contrib.auth.decorators import user_passes_test
from django.views.decorators.http import require_POST
from django.shortcuts import get_object_or_404

from django.db.models import F, Q

from .models import Player, PlayerRole, Role
from .forms import PlayerRegistrationForm
from .permissions import role_required, has_role

from decimal import Decimal

from accounts.models import PlayerProfile
from game.models import (
    Season,
    PlayerSeasonStats,
    RankTier,
    Match,
    MatchParticipant,
    QueueEntry,
)

from django.core.paginator import Paginator
from django.db import transaction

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

@role_required("ADMINISTRATOR", "MODERATOR")
def admin_dashboard_view(request):
    active_matches = Match.objects.filter(
        status=Match.Status.IN_PROGRESS
    ).select_related(
        "season",
        "region"
    ).order_by("-created_at")[:5]

    context = {
        "players_count": Player.objects.count(),
        "blocked_players_count": Player.objects.filter(
            is_blocked=True
        ).count(),
        "matches_count": Match.objects.count(),
        "active_matches_count": Match.objects.filter(
            status=Match.Status.IN_PROGRESS
        ).count(),
        "completed_matches_count": Match.objects.filter(
            status=Match.Status.COMPLETED
        ).count(),
        "waiting_players_count": QueueEntry.objects.filter(
            status=QueueEntry.Status.WAITING
        ).count(),
        "active_matches": active_matches,
        "is_admin": has_role(request.user, "ADMINISTRATOR"),
    }

    return render(request, "accounts/admin_dashboard.html", context)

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

@role_required("ADMINISTRATOR", "MODERATOR")
def admin_players_view(request):
    players = Player.objects.select_related(
        "profile"
    ).prefetch_related(
        "playerrole_set__role"
    )

    search = request.GET.get("search", "").strip()
    status = request.GET.get("status", "")
    role = request.GET.get("role", "")
    ordering = request.GET.get("ordering", "-registered_at")

    if search:
        players = players.filter(
            Q(username__icontains=search)
            | Q(email__icontains=search)
            | Q(profile__display_name__icontains=search)
        )

    if status == "active":
        players = players.filter(is_blocked=False)
    elif status == "blocked":
        players = players.filter(is_blocked=True)

    if role:
        players = players.filter(
            playerrole__role__name=role
        )

    allowed_ordering = {
        "username", "-username",
        "registered_at", "-registered_at",
    }

    if ordering not in allowed_ordering:
        ordering = "-registered_at"

    players = players.distinct().order_by(ordering)

    paginator = Paginator(players, 20)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(request, "accounts/admin_players.html", {
        "page_obj": page_obj,
        "search": search,
        "status": status,
        "selected_role": role,
        "ordering": ordering,
        "roles": Role.objects.all().order_by("name"),
        "can_manage_roles": has_role(request.user, "ADMINISTRATOR"),
    })

@role_required("ADMINISTRATOR", "MODERATOR")
@require_POST
def block_player_view(request, player_id):
    player = get_object_or_404(Player, pk=player_id)

    if player == request.user:
        messages.error(request, "Нельзя заблокировать самого себя.")
        return redirect("accounts:admin_players")

    if (
        has_role(request.user, "MODERATOR")
        and has_role(player, "MODERATOR", "ADMINISTRATOR")
    ):
        messages.error(
            request,
            "Модератор не может блокировать других модераторов и администраторов."
        )
        return redirect("accounts:admin_players")

    if player.is_blocked:
        player.is_blocked = False
        messages.success(
            request,
            f"Аккаунт {player.username} разблокирован."
        )
    else:
        player.is_blocked = True
        messages.success(
            request,
            f"Аккаунт {player.username} заблокирован."
        )

    player.save(update_fields=["is_blocked"])
    return redirect("accounts:admin_players")

@role_required("ADMINISTRATOR")
@require_POST
def manage_player_role_view(request, player_id):
    action = request.POST.get("action")
    role_id = request.POST.get("role_id")

    if action not in ("assign", "remove"):
        messages.error(request, "Некорректное действие.")
        return redirect("accounts:admin_players")

    with transaction.atomic():
        player = get_object_or_404(
            Player.objects.select_for_update(),
            pk=player_id
        )

        role = get_object_or_404(
            Role.objects.select_for_update(),
            pk=role_id,
            name__in=["MODERATOR", "ADMINISTRATOR"]
        )

        if action == "assign":
            _, created = PlayerRole.objects.get_or_create(
                player=player,
                role=role
            )

            if created:
                messages.success(
                    request,
                    f"Игроку {player.username} назначена роль {role.name}."
                )
            else:
                messages.info(request, "У игрока уже есть эта роль.")

        else:
            if (
                role.name == "ADMINISTRATOR"
                and player.pk == request.user.pk
            ):
                messages.error(
                    request,
                    "Нельзя снять роль администратора с собственного аккаунта."
                )
                return redirect("accounts:admin_players")

            if role.name == "ADMINISTRATOR":
                admin_count = PlayerRole.objects.filter(
                    role=role
                ).count()

                if admin_count <= 1:
                    messages.error(
                        request,
                        "Нельзя снять роль у последнего администратора."
                    )
                    return redirect("accounts:admin_players")

            deleted, _ = PlayerRole.objects.filter(
                player=player,
                role=role
            ).delete()

            if deleted:
                messages.success(
                    request,
                    f"У игрока {player.username} снята роль {role.name}."
                )
            else:
                messages.info(request, "У игрока нет этой роли.")

    return redirect("accounts:admin_players")