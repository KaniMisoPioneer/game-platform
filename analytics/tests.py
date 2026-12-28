from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from pathlib import Path

from django.test import TestCase, TransactionTestCase

from accounts.models import Player, PlayerProfile
from game.models import (
    Season,
    Region,
    PlayerSeasonStats,
    Match,
    MatchSide,
    MatchParticipant,
)

from analytics.services.reports import (
    get_player_report,
    get_leaderboard,
    get_player_match_history,
    get_season_summary,
    get_daily_match_activity,
    get_player_streaks,
)

from analytics.services.exports import (
    export_players_csv,
    export_players_pdf,
)

from analytics.services.materialized_views import (
    refresh_player_season_analytics,
)


class AnalyticsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.season = Season.objects.get(status=Season.Status.ACTIVE)

        cls.region = Region.objects.create(
            code="TEST",
            name="Тестовый регион",
        )

        cls.players = []

        for i in range(10):
            player = Player.objects.create_user(
                username=f"analytics_player_{i}",
                email=f"analytics_{i}@example.com",
                password="TestPassword123!",
            )

            PlayerProfile.objects.create(
                player=player,
                display_name=f"Игрок {i}",
            )

            PlayerSeasonStats.objects.create(
                player=player,
                season=cls.season,
                rating_mu=Decimal(2000 - i * 50),
                rating_sigma=Decimal("100"),
            )

            cls.players.append(player)

        cls.matches = []

        results = [1, 1, 2, None]

        for index, winner_side in enumerate(results):
            ended_at = datetime(
                2026, 1, 1 + index, 12, 0,
                tzinfo=dt_timezone.utc,
            )

            match = Match.objects.create(
                season=cls.season,
                region=cls.region,
                status=Match.Status.COMPLETED,
                started_at=ended_at - timedelta(minutes=20),
                ended_at=ended_at,
                result_received_at=ended_at + timedelta(seconds=5),
                winner_side=winner_side,
                external_match_id=f"analytics-test-{index}",
                result_source="TEST",
            )

            cls.matches.append(match)

            MatchSide.objects.create(
                match=match,
                side_number=1,
            )
            MatchSide.objects.create(
                match=match,
                side_number=2,
            )

            for player_index, player in enumerate(cls.players):
                side_number = 1 if player_index < 5 else 2

                before = Decimal("1500") + index * 10

                if winner_side is None:
                    after = before
                elif side_number == winner_side:
                    after = before + Decimal("10")
                else:
                    after = before - Decimal("10")

                MatchParticipant.objects.create(
                    match=match,
                    player=player,
                    side_number=side_number,
                    rating_mu_before=before,
                    rating_sigma_before=Decimal("200"),
                    rating_mu_after=after,
                    rating_sigma_after=Decimal("190"),
                )

    def test_player_report(self):
        report = get_player_report(
            season_id=self.season.pk,
            search="analytics_player_0",
            min_matches=4,
        )

        self.assertEqual(len(report), 1)
        self.assertEqual(report[0]["matches_played"], 4)
        self.assertEqual(report[0]["wins"], 2)
        self.assertEqual(report[0]["losses"], 1)
        self.assertEqual(report[0]["draws"], 1)
        self.assertEqual(report[0]["win_rate"], Decimal("66.67"))

    def test_leaderboard(self):
        leaderboard = get_leaderboard(
            season_id=self.season.pk,
            limit=10,
        )

        self.assertEqual(len(leaderboard), 10)
        self.assertEqual(leaderboard[0]["player_id"], self.players[0].pk)
        self.assertEqual(leaderboard[0]["position"], 1)

    def test_player_match_history(self):
        history = get_player_match_history(
            player_id=self.players[0].pk,
            season_id=self.season.pk,
        )

        self.assertEqual(len(history), 4)
        self.assertEqual(history[0]["result"], "DRAW")
        self.assertEqual(history[1]["result"], "LOSS")
        self.assertEqual(
            history[1]["difference_from_previous_match"],
            Decimal("-10.000"),
        )

    def test_season_summary(self):
        summary = get_season_summary(self.season.pk)

        self.assertEqual(len(summary), 1)
        self.assertEqual(summary[0]["completed_matches"], 4)
        self.assertEqual(
            summary[0]["avg_match_duration_minutes"],
            Decimal("20.00"),
        )

    def test_daily_match_activity(self):
        activity = get_daily_match_activity(
            self.season.pk,
            datetime(2026, 1, 1).date(),
            datetime(2026, 1, 4).date(),
        )

        self.assertEqual(len(activity), 4)
        self.assertEqual(activity[0]["completed_matches"], 1)
        self.assertEqual(activity[0]["side_1_wins"], 1)
        self.assertEqual(activity[2]["side_2_wins"], 1)
        self.assertEqual(activity[3]["draws"], 1)

    def test_invalid_activity_period(self):
        with self.assertRaises(ValueError):
            get_daily_match_activity(
                self.season.pk,
                datetime(2026, 1, 5).date(),
                datetime(2026, 1, 1).date(),
            )

    def test_recursive_player_streaks(self):
        streaks = get_player_streaks(
            player_id=self.players[0].pk,
            season_id=self.season.pk,
        )

        self.assertEqual(streaks["current_result"], "DRAW")
        self.assertEqual(streaks["current_streak"], 0)
        self.assertEqual(streaks["max_win_streak"], 2)
        self.assertEqual(streaks["max_loss_streak"], 1)

    def test_csv_export(self):
        response = export_players_csv(self.season.pk)

        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response["Content-Type"])
        self.assertIn(
            "player_analytics_",
            response["Content-Disposition"],
        )

        content = response.content.decode("utf-8-sig")

        self.assertIn("Игрок", content)
        self.assertIn("analytics_player_0", content)

    def test_pdf_export(self):
        font_path = Path("/usr/share/fonts/TTF/DejaVuSans.ttf")

        if not font_path.exists():
            self.skipTest("Шрифт DejaVuSans не установлен.")

        response = export_players_pdf(self.season.pk)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertTrue(response.content.startswith(b"%PDF"))


class MaterializedViewTests(TransactionTestCase):
    def test_refresh_materialized_view(self):
        refresh_player_season_analytics()

        from django.db import connection

        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT COUNT(*) FROM mv_player_season_analytics"
            )
            count = cursor.fetchone()[0]

        self.assertGreaterEqual(count, 0)
