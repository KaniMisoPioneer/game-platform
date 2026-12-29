from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from accounts.permissions import role_required
from .services.materialized_views import refresh_player_season_analytics

from django.db import connection
from django.shortcuts import get_object_or_404

from game.models import Season

from django.http import HttpResponse
from django.views.decorators.http import require_GET

from .services.exports import export_players_csv


from .services.exports import export_players_pdf

from .services.reports import (
    get_daily_match_activity,
    get_match_result_distribution,
)

from .services.charts import (
    build_activity_chart,
    build_result_chart,
    build_rating_chart,
)

@login_required
@role_required("ADMINISTRATOR")
@require_GET
def export_pdf_view(request):
    season_id = request.GET.get("season")

    if not season_id or not season_id.isdigit():
        return HttpResponse("Не указан корректный сезон.", status=400)

    if not Season.objects.filter(pk=season_id).exists():
        return HttpResponse("Сезон не найден.", status=404)

    return export_players_pdf(int(season_id))

@login_required
@role_required("ADMINISTRATOR")
@require_POST
def refresh_analytics_view(request):
    try:
        refresh_player_season_analytics()
        messages.success(
            request,
            "Аналитические данные успешно обновлены."
        )
    except Exception:
        messages.error(
            request,
            "Не удалось обновить аналитические данные."
        )

    return redirect("analytics:dashboard")


@login_required
@role_required("ADMINISTRATOR")
def analytics_dashboard_view(request):
    seasons = Season.objects.order_by("-start_date")

    selected_season_id = request.GET.get("season")

    if selected_season_id:
        season = get_object_or_404(
            Season,
            pk=selected_season_id,
        )
    else:
        season = seasons.filter(
            status=Season.Status.ACTIVE
        ).first()

    metrics = None
    leaderboard = []
    activity_labels = []
    activity_values = []
    result_distribution = []
    rating_labels = []
    rating_values = []

    if season:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    COALESCE(SUM(matches_played) / 10, 0)
                        AS completed_matches,

                    ROUND(
                        100.0 * SUM(wins)
                        / NULLIF(SUM(wins + losses), 0),
                        2
                    ) AS win_rate,

                    ROUND(
                        (
                            SUM(avg_rating_change * matches_played)
                            / NULLIF(SUM(matches_played), 0)
                        )::numeric,
                        3
                    ) AS avg_rating_change

                FROM mv_player_season_analytics
                WHERE season_id = %s
                """,
                [season.pk],
            )

            row = cursor.fetchone()

        metrics = {
            "completed_matches": int(row[0]),
            "win_rate": row[1],
            "avg_rating_change": row[2],
        }

        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    RANK() OVER (
                        ORDER BY conservative_rating DESC
                    ) AS position,
                    username,
                    display_name,
                    conservative_rating,
                    matches_played,
                    win_rate
                FROM mv_player_season_analytics
                WHERE season_id = %s
                ORDER BY conservative_rating DESC
                LIMIT 10
                """,
                [season.pk],
            )

            columns = [column[0] for column in cursor.description]
            leaderboard = [
                dict(zip(columns, row))
                for row in cursor.fetchall()
            ]

        activity = get_daily_match_activity(
            season.pk,
            season.start_date,
            season.end_date,
        )

        activity_labels = [
            item["match_date"].strftime("%d.%m.%Y")
            for item in activity
        ]

        activity_values = [
            int(item["completed_matches"])
            for item in activity
        ]

        distribution = get_match_result_distribution(season.pk)

        result_distribution = [
            int(distribution["side_1_wins"]),
            int(distribution["side_2_wins"]),
            int(distribution["draws"]),
        ]

        rating_labels = [
            player["display_name"]
            for player in leaderboard
        ]

        rating_values = [
            float(player["conservative_rating"])
            for player in leaderboard
        ]

    activity_chart = build_activity_chart(
        activity_labels,
        activity_values,
    )

    result_chart = build_result_chart(result_distribution)

    rating_chart = build_rating_chart(
        rating_labels,
        rating_values,
    )

    return render(request, "analytics/dashboard.html", {
        "seasons": seasons,
        "selected_season": season,
        "metrics": metrics,
        "leaderboard": leaderboard,
        "activity_labels": activity_labels,
        "activity_values": activity_values,
        "result_distribution": result_distribution,
        "rating_labels": rating_labels,
        "rating_values": rating_values,
        "activity_chart": activity_chart,
        "result_chart": result_chart,
        "rating_chart": rating_chart,
    })


@login_required
@role_required("ADMINISTRATOR")
@require_GET
def export_csv_view(request):
    season_id = request.GET.get("season")

    if not season_id or not season_id.isdigit():
        return HttpResponse("Не указан корректный сезон.", status=400)

    if not Season.objects.filter(pk=season_id).exists():
        return HttpResponse("Сезон не найден.", status=404)

    return export_players_csv(int(season_id))