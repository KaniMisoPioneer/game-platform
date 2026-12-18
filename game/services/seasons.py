from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from accounts.models import Player
from game.models import (
    Season,
    PlayerSeasonStats,
    PlayerRankHistory,
    RankTier,
)


DEFAULT_MU = Decimal("1500")
DEFAULT_SIGMA = Decimal("250")


def get_rank(rating, ranks):
    for rank in ranks:
        if (
            rating >= rank.min_rating
            and (
                rank.max_rating is None
                or rating <= rank.max_rating
            )
        ):
            return rank

    return None



@transaction.atomic
def activate_season(season_id, today=None):
    today = today or timezone.localdate()

    seasons = list(
        Season.objects.select_for_update().order_by("pk")
    )

    season = next(
        (item for item in seasons if item.pk == season_id),
        None
    )

    if season is None:
        raise ValueError("Сезон не найден.")

    if season.status != Season.Status.PLANNED:
        raise ValueError(
            "Активировать можно только запланированный сезон."
        )

    if season.start_date > today:
        raise ValueError(
            "Нельзя активировать сезон до даты его начала."
        )

    active_seasons = [
        item for item in seasons
        if item.status == Season.Status.ACTIVE
    ]

    if len(active_seasons) > 1:
        raise ValueError(
            "В базе обнаружено несколько активных сезонов."
        )

    if (
        PlayerSeasonStats.objects.filter(season=season).exists()
        or PlayerRankHistory.objects.filter(season=season).exists()
    ):
        raise ValueError(
            "Для этого сезона уже существуют игровые данные."
        )

    for other in seasons:
        if other.pk == season.pk:
            continue

        overlaps = (
            other.start_date <= season.end_date
            and other.end_date >= season.start_date
        )

        if overlaps:
            raise ValueError(
                f"Даты сезона пересекаются с сезоном «{other.name}»."
            )

    previous_candidates = [
        item for item in seasons
        if item.status in (
            Season.Status.ACTIVE,
            Season.Status.COMPLETED
        )
        and item.end_date < season.start_date
    ]

    previous_season = max(
        previous_candidates,
        key=lambda item: item.end_date,
        default=None
    )

    if active_seasons and active_seasons[0] != previous_season:
        raise ValueError(
            "Активный сезон не является предыдущим по датам."
        )

    now = timezone.now()
    previous_stats = {}

    if previous_season:
        previous_stats = {
            stat.player_id: (stat.rating_mu, stat.rating_sigma)
            for stat in PlayerSeasonStats.objects.select_for_update().filter(
                season=previous_season
            )
        }

        PlayerRankHistory.objects.filter(
            season=previous_season,
            ended_at__isnull=True
        ).update(ended_at=now)

        if previous_season.status == Season.Status.ACTIVE:
            previous_season.status = Season.Status.COMPLETED
            previous_season.save(update_fields=["status"])

    ranks = list(
        RankTier.objects.select_for_update().order_by("rank_order")
    )

    players = Player.objects.all().only("player_id")

    stats_to_create = []
    history_to_create = []

    for player in players:
        mu, sigma = previous_stats.get(
            player.pk,
            (DEFAULT_MU, DEFAULT_SIGMA)
        )

        stats_to_create.append(
            PlayerSeasonStats(
                player=player,
                season=season,
                rating_mu=mu,
                rating_sigma=sigma,
            )
        )

        conservative_rating = mu - 3 * sigma
        rank = get_rank(conservative_rating, ranks)

        if rank is None:
            raise ValueError(
                f"Для рейтинга игрока {player.pk} не найден подходящий ранг."
            )

        history_to_create.append(
            PlayerRankHistory(
                player=player,
                season=season,
                rank=rank,
                achieved_at=now,
            )
        )

    season.status = Season.Status.ACTIVE
    season.save(update_fields=["status"])

    PlayerSeasonStats.objects.bulk_create(stats_to_create)
    PlayerRankHistory.objects.bulk_create(history_to_create)

    return season

@transaction.atomic
def complete_season(season_id):
    seasons = list(
        Season.objects.select_for_update().order_by("pk")
    )

    season = next(
        (item for item in seasons if item.pk == season_id),
        None
    )

    if season is None:
        raise ValueError("Сезон не найден.")

    if season.status != Season.Status.ACTIVE:
        raise ValueError("Завершить можно только активный сезон.")

    now = timezone.now()

    PlayerRankHistory.objects.filter(
        season=season,
        ended_at__isnull=True
    ).update(ended_at=now)

    season.status = Season.Status.COMPLETED
    season.save(update_fields=["status"])

    return season
