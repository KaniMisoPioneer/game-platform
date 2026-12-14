from decimal import Decimal
from itertools import combinations

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from accounts.models import Player

from game.models import (
    Season,
    Region,
    PlayerSeasonStats,
    Match,
    QueueEntry,
    MatchSide,
    MatchParticipant,
)


INITIAL_RATING_RANGE = Decimal("100")
RATING_RANGE_STEP = Decimal("50")
EXPANSION_INTERVAL_SECONDS = 30

MAX_PING_MS = 100
TEAM_SIZE = 5
MATCH_SIZE = TEAM_SIZE * 2


def get_rating_range(queued_at, now=None):
    if now is None:
        now = timezone.now()

    elapsed = max(0, (now - queued_at).total_seconds())
    steps = int(elapsed // EXPANSION_INTERVAL_SECONDS)

    return INITIAL_RATING_RANGE + steps * RATING_RANGE_STEP


def join_queue(player, region, ping_ms):
    try:
        ping_ms = int(ping_ms)
    except (TypeError, ValueError):
        raise ValidationError("Некорректное значение пинга.")

    if ping_ms < 1 or ping_ms > MAX_PING_MS:
        raise ValidationError(
            f"Пинг должен быть от 1 до {MAX_PING_MS} мс."
        )

    if isinstance(region, Region):
        region_id = region.pk
    else:
        try:
            region_id = int(region)
        except (TypeError, ValueError):
            raise ValidationError("Некорректный регион.")

    with transaction.atomic():
        locked_player = Player.objects.select_for_update().get(
            pk=player.pk
        )

        if not locked_player.is_active:
            raise ValidationError("Заблокированный игрок не может искать матч.")

        if QueueEntry.objects.filter(
            player=locked_player,
            status=QueueEntry.Status.WAITING
        ).exists():
            raise ValidationError("Игрок уже находится в очереди.")

        active_match = MatchParticipant.objects.filter(
            player=locked_player,
            match__status__in=[
                Match.Status.SCHEDULED,
                Match.Status.IN_PROGRESS,
            ],
        ).exists()

        if active_match:
            raise ValidationError("Игрок уже участвует в активном матче.")

        region_obj = Region.objects.filter(pk=region_id).first()

        if region_obj is None:
            raise ValidationError("Указанный регион не существует.")

        season = Season.objects.filter(
            status=Season.Status.ACTIVE
        ).first()

        if season is None:
            raise ValidationError("Нет активного сезона.")

        stats = PlayerSeasonStats.objects.select_for_update().filter(
            player=locked_player,
            season=season,
        ).first()

        if stats is None:
            raise ValidationError("У игрока отсутствует рейтинг в текущем сезоне.")

        entry = QueueEntry.objects.create(
            player=locked_player,
            region=region_obj,
            rating_at_entry=stats.rating,
            max_ping_ms=ping_ms,
        )

    # Сразу после добавления игрока пробуем собрать матч.
    run_matchmaking(region_id)

    entry.refresh_from_db()
    return entry


def leave_queue(player):
    region_id = QueueEntry.objects.filter(
        player=player,
        status=QueueEntry.Status.WAITING,
    ).values_list("region_id", flat=True).first()

    if region_id is None:
        raise ValidationError("Игрок не находится в очереди.")

    with transaction.atomic():
        # Сериализуем изменение очереди и создание матчей в регионе.
        Region.objects.select_for_update().get(pk=region_id)

        locked_player = Player.objects.select_for_update().get(
            pk=player.pk
        )

        entry = QueueEntry.objects.select_for_update().filter(
            player=locked_player,
            status=QueueEntry.Status.WAITING,
        ).first()

        if entry is None:
            raise ValidationError("Игрок уже покинул очередь или получил матч.")

        entry.status = QueueEntry.Status.CANCELLED
        entry.closed_at = timezone.now()
        entry.save(update_fields=["status", "closed_at"])

    return entry


def _find_players(entries, now):
    for anchor in entries:
        allowed_range = get_rating_range(anchor.queued_at, now)

        min_rating = anchor.rating_at_entry - allowed_range
        max_rating = anchor.rating_at_entry + allowed_range

        candidates = [
            entry
            for entry in entries
            if min_rating <= entry.rating_at_entry <= max_rating
        ]

        if len(candidates) < MATCH_SIZE:
            continue

        # Обязательно включаем игрока, относительно которого
        # рассчитывался диапазон рейтинга.
        selected = [anchor]

        selected.extend(
            entry
            for entry in candidates
            if entry.pk != anchor.pk
        )

        selected = selected[:MATCH_SIZE]

        return selected

    return None


def balance_teams(entries):
    if len(entries) != MATCH_SIZE:
        raise ValueError("Для формирования сторон необходимо 10 игроков.")

    first_player = entries[0]

    best_difference = None
    best_side_one = None
    best_side_two = None

    # Перебираем все уникальные варианты распределения 5 на 5.
    # Первого игрока всегда помещаем в первую сторону,
    # чтобы не проверять зеркальные варианты повторно.
    for selected in combinations(entries[1:], TEAM_SIZE - 1):
        side_one = [first_player, *selected]

        side_one_ids = {
            entry.pk for entry in side_one
        }

        side_two = [
            entry
            for entry in entries
            if entry.pk not in side_one_ids
        ]

        rating_one = sum(
            (entry.rating_at_entry for entry in side_one),
            Decimal("0"),
        )

        rating_two = sum(
            (entry.rating_at_entry for entry in side_two),
            Decimal("0"),
        )

        difference = abs(rating_one - rating_two)

        if best_difference is None or difference < best_difference:
            best_difference = difference
            best_side_one = side_one
            best_side_two = side_two

    return best_side_one, best_side_two


def _create_match(entries, region, season, now):
    side_one, side_two = balance_teams(entries)

    player_ids = [
        entry.player_id for entry in entries
    ]

    stats = list(
        PlayerSeasonStats.objects.select_for_update()
        .filter(
            player_id__in=player_ids,
            season=season,
        )
        .order_by("player_id")
    )

    stats_by_player = {
        stat.player_id: stat
        for stat in stats
    }

    if len(stats_by_player) != MATCH_SIZE:
        raise ValidationError(
            "Не удалось получить рейтинги всех участников."
        )

    # Матч считается начавшимся сразу после успешного подбора.
    match = Match.objects.create(
        season=season,
        region=region,
        status=Match.Status.IN_PROGRESS,
        started_at=now,
    )

    MatchSide.objects.bulk_create([
        MatchSide(match=match, side_number=1),
        MatchSide(match=match, side_number=2),
    ])

    participants = []

    for side_number, team in (
        (1, side_one),
        (2, side_two),
    ):
        for entry in team:
            stat = stats_by_player.get(entry.player_id)

            if stat is None:
                raise ValidationError(
                    f"Отсутствует рейтинг игрока {entry.player_id}."
                )

            participants.append(
                MatchParticipant(
                    match=match,
                    player_id=entry.player_id,
                    side_number=side_number,

                    rating_before=stat.rating,
                    rating_deviation_before=stat.rating_deviation,
                    volatility_before=stat.volatility,
                )
            )

    MatchParticipant.objects.bulk_create(participants)

    # Все десять записей очереди связываем с созданным матчем.
    for entry in entries:
        entry.status = QueueEntry.Status.MATCHED
        entry.match = match
        entry.closed_at = now

    QueueEntry.objects.bulk_update(
        entries,
        ["status", "match", "closed_at"],
    )

    return match


def run_matchmaking(region):
    if isinstance(region, Region):
        region_id = region.pk
    else:
        try:
            region_id = int(region)
        except (TypeError, ValueError):
            raise ValidationError("Некорректный регион.")

    created_matches = []

    with transaction.atomic():
        # Блокируем регион: два параллельных процесса
        # не смогут одновременно подобрать одних игроков.
        region_obj = Region.objects.select_for_update().filter(
            pk=region_id
        ).first()

        if region_obj is None:
            raise ValidationError("Указанный регион не существует.")

        season = Season.objects.select_for_update().filter(
            status=Season.Status.ACTIVE
        ).first()

        if season is None:
            raise ValidationError("Нет активного сезона.")

        while True:
            # Блокируем ожидающие записи очереди.
            waiting_entries = list(
                QueueEntry.objects.select_for_update()
                .filter(
                    region=region_obj,
                    status=QueueEntry.Status.WAITING,
                    max_ping_ms__lte=MAX_PING_MS,
                )
                .order_by("queued_at", "queue_entry_id")
            )

            if len(waiting_entries) < MATCH_SIZE:
                break

            player_ids = [
                entry.player_id for entry in waiting_entries
            ]

            # Исключаем заблокированных игроков.
            blocked_ids = set(
                Player.objects.filter(
                    pk__in=player_ids,
                    is_blocked=True,
                ).values_list("pk", flat=True)
            )

            # Игроки, уже участвующие в активных матчах,
            # также не должны попадать в новый матч.
            busy_ids = set(
                MatchParticipant.objects.filter(
                    player_id__in=player_ids,
                    match__status__in=[
                        Match.Status.SCHEDULED,
                        Match.Status.IN_PROGRESS,
                    ],
                ).values_list("player_id", flat=True)
            )

            unavailable_ids = blocked_ids | busy_ids

            if unavailable_ids:
                invalid_entries = [
                    entry
                    for entry in waiting_entries
                    if entry.player_id in unavailable_ids
                ]

                for entry in invalid_entries:
                    entry.status = QueueEntry.Status.CANCELLED
                    entry.closed_at = timezone.now()

                QueueEntry.objects.bulk_update(
                    invalid_entries,
                    ["status", "closed_at"],
                )

                waiting_entries = [
                    entry
                    for entry in waiting_entries
                    if entry.player_id not in unavailable_ids
                ]

            if len(waiting_entries) < MATCH_SIZE:
                break

            now = timezone.now()

            selected = _find_players(waiting_entries, now)

            if selected is None:
                break

            match = _create_match(
                entries=selected,
                region=region_obj,
                season=season,
                now=now,
            )

            created_matches.append(match)

    return created_matches