from django.db import IntegrityError
import os
import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from datetime import timedelta

from django.db import transaction, connection
from django.utils import timezone

from game.models import (
    Season,
    Region,
    PlayerSeasonStats,
    Match,
    MatchSide,
    MatchParticipant,
    QueueEntry,
)
from game.services.match_result import process_match_result


class RollbackTest(Exception):
    pass


def create_test_match(stats_group, season, region):
    now = timezone.now()
    started_at = now - timedelta(minutes=10)
    ended_at = now - timedelta(minutes=1)

    match = Match.objects.create(
        season=season,
        region=region,
        status="IN_PROGRESS",
        started_at=started_at,
    )

    MatchSide.objects.bulk_create([
        MatchSide(match=match, side_number=1),
        MatchSide(match=match, side_number=2),
    ])

    participants = []

    for index, stat in enumerate(stats_group):
        participants.append(
            MatchParticipant(
                match=match,
                player_id=stat.player_id,
                side_number=1 if index < 5 else 2,
                rating_mu_before=stat.rating_mu,
                rating_sigma_before=stat.rating_sigma,
            )
        )

    MatchParticipant.objects.bulk_create(participants)

    return match, ended_at


try:
    with transaction.atomic():
        season = Season.objects.get(status="ACTIVE")
        region = Region.objects.get(code="EU")

        busy_players = MatchParticipant.objects.filter(
            match__status="IN_PROGRESS"
        ).values_list("player_id", flat=True)

        waiting_players = QueueEntry.objects.filter(
            status="WAITING"
        ).values_list("player_id", flat=True)

        stats = list(
            PlayerSeasonStats.objects
            .select_related("player")
            .filter(
                season=season,
                player__is_blocked=False,
            )
            .exclude(player_id__in=busy_players)
            .exclude(player_id__in=waiting_players)
            .order_by("player_id")[:20]
        )

        if len(stats) < 20:
            raise ValueError("Недостаточно свободных игроков для теста")

        print("Создаём тестовый матч для проверки победы...")

        match, ended_at = create_test_match(
            stats[:10], season, region
        )

        match, already_processed = process_match_result(
            match_id=match.pk,
            winner_side=1,
            external_match_id="test-win-001",
            result_source="test",
            ended_at=ended_at,
        )

        assert match.status == "COMPLETED"
        assert match.winner_side == 1
        assert not already_processed

        participants = list(
            MatchParticipant.objects.filter(match=match)
        )

        assert len(participants) == 10
        assert all(
            p.rating_mu_after is not None
            and p.rating_sigma_after is not None
            for p in participants
        )

        print("Победа обработана, рейтинги обновлены.")

        ratings_before_repeat = {
            s.player_id: (s.rating_mu, s.rating_sigma)
            for s in PlayerSeasonStats.objects.filter(
                season=season,
                player_id__in=[p.player_id for p in participants],
            )
        }

        match, already_processed = process_match_result(
            match_id=match.pk,
            winner_side=1,
            external_match_id="test-win-001",
            result_source="test",
            ended_at=ended_at,
        )

        assert already_processed

        ratings_after_repeat = {
            s.player_id: (s.rating_mu, s.rating_sigma)
            for s in PlayerSeasonStats.objects.filter(
                season=season,
                player_id__in=[p.player_id for p in participants],
            )
        }

        assert ratings_before_repeat == ratings_after_repeat

        print("Повторный результат не изменил рейтинги.")

        print("Создаём тестовый матч для проверки ничьей...")

        draw_match, draw_ended_at = create_test_match(
            stats[10:20], season, region
        )

        draw_match, already_processed = process_match_result(
            match_id=draw_match.pk,
            winner_side=None,
            external_match_id="test-draw-001",
            result_source="test",
            ended_at=draw_ended_at,
        )

        assert draw_match.status == "COMPLETED"
        assert draw_match.winner_side is None
        assert not already_processed

        draw_participants = MatchParticipant.objects.filter(
            match=draw_match
        )

        assert draw_participants.count() == 10
        assert all(
            p.rating_mu_after is not None
            and p.rating_sigma_after is not None
            for p in draw_participants
        )

        print("Ничья обработана, рейтинги обновлены.")

        print("Проверяем повторное использование внешнего ID...")

        duplicate_stats = list(
            PlayerSeasonStats.objects
            .filter(
                season=season,
                player_id__in=[s.player_id for s in stats[:10]],
            )
            .order_by("player_id")
        )

        duplicate_match, duplicate_ended_at = create_test_match(
            duplicate_stats, season, region
        )

        try:
            process_match_result(
                match_id=duplicate_match.pk,
                winner_side=1,
                external_match_id="test-win-001",
                result_source="test",
                ended_at=duplicate_ended_at,
            )
        except IntegrityError:
            print("Повторное использование внешнего ID запрещено.")
        else:
            raise AssertionError("Обнаружен дубликат внешнего ID")

        print("Проверяем защиту завершённого матча...")

        try:
            process_match_result(
                match_id=match.pk,
                winner_side=2,
                external_match_id="test-win-002",
                result_source="test",
                ended_at=ended_at,
            )
        except ValueError:
            print("Изменение результата завершённого матча запрещено.")
        else:
            raise AssertionError("Завершённый матч был изменён")

        with connection.cursor() as cursor:
            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")

        print("Все проверки ограничений БД пройдены.")

        raise RollbackTest

except RollbackTest:
    print("Транзакция отменена. Тестовые данные не сохранены.")
    print("Все проверки успешно пройдены.")
