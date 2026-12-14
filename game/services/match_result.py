from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from game.models import Match, MatchParticipant, PlayerSeasonStats
from game.services.trueskill_rating import calculate_match_ratings


@transaction.atomic
def process_match_result(
    match_id,
    winner_side,
    external_match_id,
    result_source,
    ended_at=None
):
    if winner_side not in (1, 2, None):
        raise ValueError("winner_side должен быть 1, 2 или None")

    external_match_id = external_match_id.strip()
    result_source = result_source.strip()

    if not external_match_id or not result_source:
        raise ValueError("Не указан внешний идентификатор или источник результата")

    match = Match.objects.select_for_update().get(pk=match_id)

    if match.status == "COMPLETED":
        same_result = (
            match.external_match_id == external_match_id
            and match.result_source == result_source
            and match.winner_side == winner_side
            and (ended_at is None or match.ended_at == ended_at)
        )

        if same_result:
            return match, True

        raise ValueError("Для этого матча уже зарегистрирован другой результат")

    if match.status != "IN_PROGRESS":
        raise ValueError("Матч не находится в процессе игры")

    now = timezone.now()

    if ended_at is None:
        ended_at = now

    if ended_at < match.started_at or ended_at > now:
        raise ValueError("Некорректное время завершения матча")

    participants = list(
        MatchParticipant.objects
        .select_for_update()
        .filter(match=match)
        .order_by("side_number", "player_id")
    )

    if len(participants) != 10:
        raise ValueError("В матче должно быть ровно 10 участников")

    if (
        sum(p.side_number == 1 for p in participants) != 5
        or sum(p.side_number == 2 for p in participants) != 5
    ):
        raise ValueError("В каждой стороне должно быть ровно 5 игроков")

    player_ids = [p.player_id for p in participants]

    stats = list(
        PlayerSeasonStats.objects
        .select_for_update()
        .filter(season=match.season, player_id__in=player_ids)
    )

    if len(stats) != 10:
        raise ValueError("Не найдена статистика всех участников сезона")

    stats_by_player = {s.player_id: s for s in stats}

    for participant in participants:
        stat = stats_by_player[participant.player_id]

        if (
            stat.rating_mu != participant.rating_mu_before
            or stat.rating_sigma != participant.rating_sigma_before
        ):
            raise ValueError(
                f"Рейтинг игрока {participant.player_id} изменился после создания матча"
            )

    new_ratings = calculate_match_ratings(participants, winner_side)

    for participant in participants:
        mu, sigma = new_ratings[participant.player_id]

        participant.rating_mu_after = mu
        participant.rating_sigma_after = sigma

        stat = stats_by_player[participant.player_id]
        stat.rating_mu = mu
        stat.rating_sigma = sigma
        stat.updated_at = now

    MatchParticipant.objects.bulk_update(
        participants,
        ["rating_mu_after", "rating_sigma_after"]
    )

    PlayerSeasonStats.objects.bulk_update(
        stats,
        ["rating_mu", "rating_sigma", "updated_at"]
    )

    match.winner_side = winner_side
    match.ended_at = ended_at
    match.result_received_at = now
    match.external_match_id = external_match_id
    match.result_source = result_source
    match.status = "COMPLETED"

    match.save(update_fields=[
        "winner_side",
        "ended_at",
        "result_received_at",
        "external_match_id",
        "result_source",
        "status"
    ])

    return match, False
