from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import TestCase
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
from game.services.matchmaking import join_queue, leave_queue
from game.services.match_result import process_match_result


class GameTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.season = Season.objects.get(status=Season.Status.ACTIVE)
        cls.region = Region.objects.get(code="EU")

        cls.players = []

        for i in range(10):
            player = Player.objects.create_user(
                username=f"game_test_player_{i}",
                email=f"game_test_{i}@test.local",
                password="TestPassword123!"
            )

            cls.players.append(player)

            PlayerSeasonStats.objects.create(
                player=player,
                season=cls.season,
                rating_mu=Decimal("1500.000"),
                rating_sigma=Decimal("250.000")
            )

    def create_match(self):
        now = timezone.now()

        match = Match.objects.create(
            season=self.season,
            region=self.region,
            status=Match.Status.IN_PROGRESS,
            started_at=now - timedelta(minutes=30)
        )

        MatchSide.objects.bulk_create([
            MatchSide(match=match, side_number=1),
            MatchSide(match=match, side_number=2),
        ])

        participants = []

        for i, player in enumerate(self.players):
            participants.append(
                MatchParticipant(
                    match=match,
                    player=player,
                    side_number=1 if i < 5 else 2,
                    rating_mu_before=Decimal("1500.000"),
                    rating_sigma_before=Decimal("250.000")
                )
            )

        MatchParticipant.objects.bulk_create(participants)

        return match

    def test_matchmaking_creates_match_for_ten_players(self):
        entries = []

        for player in self.players:
            entries.append(
                join_queue(player, self.region, 50)
            )

        match = Match.objects.get(
            status=Match.Status.IN_PROGRESS
        )

        self.assertEqual(len(entries), 10)
        self.assertEqual(match.participants.count(), 10)
        self.assertEqual(match.sides.count(), 2)

        self.assertEqual(
            match.participants.filter(side_number=1).count(),
            5
        )
        self.assertEqual(
            match.participants.filter(side_number=2).count(),
            5
        )

        self.assertEqual(
            QueueEntry.objects.filter(
                status=QueueEntry.Status.MATCHED,
                match=match
            ).count(),
            10
        )

    def test_match_is_not_created_with_fewer_than_ten_players(self):
        for player in self.players[:9]:
            join_queue(player, self.region, 50)

        self.assertFalse(
            Match.objects.filter(
                status=Match.Status.IN_PROGRESS
            ).exists()
        )

        self.assertEqual(
            QueueEntry.objects.filter(
                status=QueueEntry.Status.WAITING
            ).count(),
            9
        )

    def test_player_can_leave_queue(self):
        entry = join_queue(
            self.players[0],
            self.region,
            50
        )

        result = leave_queue(self.players[0])

        entry.refresh_from_db()

        self.assertEqual(
            result.status,
            QueueEntry.Status.CANCELLED
        )
        self.assertEqual(
            entry.status,
            QueueEntry.Status.CANCELLED
        )
        self.assertIsNotNone(entry.closed_at)

    def test_invalid_ping_is_rejected(self):
        with self.assertRaises(ValidationError):
            join_queue(self.players[0], self.region, 150)

    def test_match_result_updates_ratings_after_win(self):
        match = self.create_match()

        result, already_processed = process_match_result(
            match.pk,
            winner_side=1,
            external_match_id="test-win-001",
            result_source="test"
        )

        self.assertFalse(already_processed)
        self.assertEqual(result.status, Match.Status.COMPLETED)
        self.assertEqual(result.winner_side, 1)

        for participant in result.participants.all():
            self.assertIsNotNone(participant.rating_mu_after)
            self.assertIsNotNone(participant.rating_sigma_after)

            stats = PlayerSeasonStats.objects.get(
                player=participant.player,
                season=self.season
            )

            self.assertEqual(
                stats.rating_mu,
                participant.rating_mu_after
            )

        winning_rating = PlayerSeasonStats.objects.filter(
            player__in=self.players[:5],
            season=self.season
        ).aggregate_total if False else None

        for player in self.players[:5]:
            stats = PlayerSeasonStats.objects.get(
                player=player,
                season=self.season
            )
            self.assertGreater(stats.rating_mu, Decimal("1500.000"))

        for player in self.players[5:]:
            stats = PlayerSeasonStats.objects.get(
                player=player,
                season=self.season
            )
            self.assertLess(stats.rating_mu, Decimal("1500.000"))

    def test_match_result_can_be_a_draw(self):
        match = self.create_match()

        result, already_processed = process_match_result(
            match.pk,
            winner_side=None,
            external_match_id="test-draw-001",
            result_source="test"
        )

        self.assertFalse(already_processed)
        self.assertEqual(result.status, Match.Status.COMPLETED)
        self.assertIsNone(result.winner_side)

        self.assertEqual(
            result.participants.filter(
                rating_mu_after__isnull=False
            ).count(),
            10
        )

    def test_repeated_match_result_is_not_processed_twice(self):
        match = self.create_match()

        process_match_result(
            match.pk,
            winner_side=1,
            external_match_id="test-repeat-001",
            result_source="test"
        )

        result, already_processed = process_match_result(
            match.pk,
            winner_side=1,
            external_match_id="test-repeat-001",
            result_source="test"
        )

        self.assertTrue(already_processed)
        self.assertEqual(result.status, Match.Status.COMPLETED)

    def test_match_result_changes_are_rolled_back_on_error(self):
        match = self.create_match()

        with patch.object(
            Match,
            "save",
            side_effect=RuntimeError("Тестовая ошибка")
        ):
            with self.assertRaises(RuntimeError):
                process_match_result(
                    match.pk,
                    winner_side=1,
                    external_match_id="test-rollback-001",
                    result_source="test"
                )

        match.refresh_from_db()

        self.assertEqual(match.status, Match.Status.IN_PROGRESS)

        self.assertEqual(
            match.participants.filter(
                rating_mu_after__isnull=False
            ).count(),
            0
        )

        for player in self.players:
            stats = PlayerSeasonStats.objects.get(
                player=player,
                season=self.season
            )
            self.assertEqual(
                stats.rating_mu,
                Decimal("1500.000")
            )
