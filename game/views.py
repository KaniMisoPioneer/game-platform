from django.core.paginator import Paginator
from django.shortcuts import render, get_object_or_404
from django.db.models import Q

from .models import Match, MatchParticipant, Season, Region

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect
from django.views.decorators.http import require_http_methods

from .models import QueueEntry, MatchParticipant
from .services.matchmaking import join_queue, leave_queue

def match_list_view(request):
    matches = Match.objects.select_related(
        "season",
        "region"
    )

    status = request.GET.get("status", "")
    season_id = request.GET.get("season", "")
    region_id = request.GET.get("region", "")
    ordering = request.GET.get("ordering", "-created_at")

    if status:
        matches = matches.filter(status=status)

    if season_id:
        matches = matches.filter(season_id=season_id)

    if region_id:
        matches = matches.filter(region_id=region_id)

    if ordering not in ("created_at", "-created_at"):
        ordering = "-created_at"

    matches = matches.order_by(ordering)

    paginator = Paginator(matches, 20)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        "game/match_list.html",
        {
            "page_obj": page_obj,
            "seasons": Season.objects.all().order_by("-start_date"),
            "regions": Region.objects.all().order_by("name"),
            "statuses": Match.Status.choices,
            "selected_status": status,
            "selected_season": season_id,
            "selected_region": region_id,
            "selected_ordering": ordering,
        }
    )


def match_detail_view(request, match_id):
    match = get_object_or_404(
        Match.objects.select_related("season", "region"),
        pk=match_id
    )

    participants = MatchParticipant.objects.filter(
        match=match
    ).select_related(
        "player"
    ).order_by(
        "side_number",
        "player__username"
    )

    sides = {
        1: participants.filter(side_number=1),
        2: participants.filter(side_number=2),
    }

    for participant in participants:
        if (
            participant.rating_mu_before is not None
            and participant.rating_mu_after is not None
        ):
            participant.rating_change = (
                participant.rating_mu_after
                - participant.rating_mu_before
            )
        else:
            participant.rating_change = None

    return render(
        request,
        "game/match_detail.html",
        {
            "match": match,
            "sides": sides,
        }
    )


@login_required
@require_http_methods(["GET", "POST"])
def matchmaking_view(request):
    if request.method == "POST":
        action = request.POST.get("action")

        if action == "join":
            try:
                region_id = int(request.POST.get("region"))
                ping_ms = int(request.POST.get("ping_ms"))

                region = get_object_or_404(Region, pk=region_id)

                entry = join_queue(
                    request.user,
                    region,
                    ping_ms
                )

                if entry.status == QueueEntry.Status.MATCHED:
                    messages.success(
                        request,
                        "Матч найден! Приятной игры."
                    )
                else:
                    messages.success(
                        request,
                        "Вы добавлены в очередь."
                    )

            except (ValueError, TypeError):
                messages.error(
                    request,
                    "Проверьте введённые данные."
                )

        elif action == "leave":
            leave_queue(request.user)
            messages.info(request, "Вы покинули очередь.")

        return redirect("game:matchmaking")

    queue_entry = QueueEntry.objects.filter(
        player=request.user,
        status=QueueEntry.Status.WAITING
    ).first()

    active_participation = MatchParticipant.objects.filter(
        player=request.user,
        match__status=Match.Status.IN_PROGRESS
    ).select_related("match").first()

    return render(
        request,
        "game/matchmaking.html",
        {
            "regions": Region.objects.all().order_by("name"),
            "queue_entry": queue_entry,
            "active_participation": active_participation,
        }
    )
