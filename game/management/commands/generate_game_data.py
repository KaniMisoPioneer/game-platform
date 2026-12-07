import random

from datetime import datetime, time, timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import Player, PlayerRole
from game.models import (
    Season,
    Region,
    RankTier,
    PlayerSeasonStats,
    PlayerRankHistory,
    Match,
    QueueEntry,
    MatchSide,
    MatchParticipant,
    Penalty,
)


class Command(BaseCommand):
    help = "Generate test matchmaking and game data"

    def add_arguments(self, parser):
        parser.add_argument("--matches", type=int, default=1000)
        parser.add_argument("--seed", type=int, default=42)

    @staticmethod
    def random_datetime(rng, start, end):
        seconds = max(0, int((end - start).total_seconds()))

        return start + timedelta(
            seconds=rng.randint(0, seconds)
        )

    @staticmethod
    def datetime_at(date_value, end_of_day=False):
        selected_time = time.max if end_of_day else time.min

        return timezone.make_aware(
            datetime.combine(date_value, selected_time)
        )

    @staticmethod
    def decimal_value(value, places=3):
        return Decimal(f"{value:.{places}f}")

    @staticmethod
    def find_rank(rating, ranks):
        for rank in ranks:
            if (
                rating >= rank.min_rating
                and (
                    rank.max_rating is None
                    or rating <= rank.max_rating
                )
            ):
                return rank

        return ranks[0]

    def handle(self, *args, **options):
        matches_count = options["matches"]
        seed = options["seed"]

        if matches_count < 1000:
            raise CommandError(
                "At least 1000 matches are required"
            )

        rng = random.Random(seed)
        now = timezone.now()

        players = list(
            Player.objects.filter(
                username__startswith="seed_"
            ).order_by("player_id")
        )

        if len(players) < 1000:
            raise CommandError(
                "At least 1000 seeded players are required. "
                "Run seed_players first."
            )

        player_ids = [player.pk for player in players]

        moderator_ids = set(
            PlayerRole.objects.filter(
                player_id__in=player_ids,
                role__name__in=["MODERATOR", "ADMINISTRATOR"]
            ).values_list("player_id", flat=True)
        )

        moderators = [
            player
            for player in players
            if player.pk in moderator_ids
        ]

        if not moderators:
            raise CommandError(
                "No moderators or administrators were found"
            )

        active_seasons = list(
            Season.objects.filter(status="ACTIVE")
        )

        if len(active_seasons) != 1:
            raise CommandError(
                "Exactly one active season is required"
            )

        active_season = active_seasons[0]

        completed_seasons = list(
            Season.objects.filter(
                status="COMPLETED"
            ).order_by("start_date")
        )

        if not completed_seasons:
            raise CommandError(
                "At least one completed season is required"
            )

        seasons = completed_seasons + [active_season]

        regions = list(Region.objects.all())
        ranks = list(RankTier.objects.all().order_by("rank_order"))

        if not regions or not ranks:
            raise CommandError(
                "Regions and ranks must be seeded first"
            )

        operational_models = [
            PlayerSeasonStats,
            PlayerRankHistory,
            Match,
            QueueEntry,
            MatchSide,
            MatchParticipant,
            Penalty,
        ]

        existing_data = [
            model.__name__
            for model in operational_models
            if model.objects.exists()
        ]

        if existing_data:
            raise CommandError(
                "Operational tables are not empty: "
                + ", ".join(existing_data)
                + ". This generator is intended to run once."
            )

        season_start = self.datetime_at(
            active_season.start_date
        )

        earliest_match = season_start + timedelta(hours=1)
        latest_match = now - timedelta(hours=3)

        if latest_match <= earliest_match:
            raise CommandError(
                "The active season does not have enough "
                "available time for match generation"
            )

        reasons = [
            "Токсичное поведение",
            "Неспортивное поведение",
            "Оскорбление других игроков",
            "Намеренное препятствование команде",
            "Выход из матча",
            "Нарушение правил сервиса",
        ]

        with transaction.atomic():

            # Player season statistics

            stats_objects = []
            season_values = {}
            active_state = {}
            active_stats = {}

            for player in players:
                base_rating = rng.uniform(700, 2250)

                for index, season in enumerate(seasons):
                    rating = self.decimal_value(
                        max(
                            300,
                            min(
                                2700,
                                base_rating
                                + rng.uniform(-120, 120)
                                + index * rng.uniform(-15, 15)
                            )
                        )
                    )

                    rd = self.decimal_value(
                        rng.uniform(35, 180)
                    )

                    volatility = self.decimal_value(
                        rng.uniform(0.035, 0.095),
                        6
                    )

                    values = {
                        "rating": rating,
                        "rd": rd,
                        "volatility": volatility,
                    }

                    season_values[
                        (player.pk, season.pk)
                    ] = values

                    stats = PlayerSeasonStats(
                        player=player,
                        season=season,
                        rating=rating,
                        rating_deviation=rd,
                        volatility=volatility,
                    )

                    stats_objects.append(stats)

                    if season.pk == active_season.pk:
                        active_state[player.pk] = values
                        active_stats[player.pk] = stats

            PlayerSeasonStats.objects.bulk_create(
                stats_objects,
                batch_size=1000
            )

            # Generate match dates and participants

            match_specs = []

            for _ in range(matches_count):
                started_at = self.random_datetime(
                    rng,
                    earliest_match,
                    latest_match
                )

                created_at = started_at - timedelta(
                    minutes=rng.randint(2, 15)
                )

                ended_at = started_at + timedelta(
                    minutes=rng.randint(25, 80)
                )

                confirmed_at = ended_at + timedelta(
                    minutes=rng.randint(1, 45)
                )

                match_specs.append({
                    "created_at": created_at,
                    "started_at": started_at,
                    "ended_at": ended_at,
                    "confirmed_at": confirmed_at,
                    "region": rng.choice(regions),
                    "players": rng.sample(players, 10),
                    "winner_side": rng.choice([1, 2]),
                    "confirmed_by": rng.choice(moderators),
                })

            match_specs.sort(
                key=lambda spec: spec["started_at"]
            )

            match_objects = [
                Match(
                    season=active_season,
                    region=spec["region"],
                    status=Match.Status.COMPLETED,
                    started_at=spec["started_at"],
                    ended_at=spec["ended_at"],
                    winner_side=spec["winner_side"],
                    confirmed_by=spec["confirmed_by"],
                    confirmed_at=spec["confirmed_at"],
                )
                for spec in match_specs
            ]

            match_objects = Match.objects.bulk_create(
                match_objects,
                batch_size=500
            )

            # Restore historical creation timestamps

            for match, spec in zip(match_objects, match_specs):
                match.created_at = spec["created_at"]

            Match.objects.bulk_update(
                match_objects,
                ["created_at"],
                batch_size=500
            )

            # Match sides

            side_objects = []

            for match in match_objects:
                side_objects.extend([
                    MatchSide(
                        match=match,
                        side_number=1
                    ),
                    MatchSide(
                        match=match,
                        side_number=2
                    ),
                ])

            MatchSide.objects.bulk_create(
                side_objects,
                batch_size=1000
            )

            # Match participants and queue entries

            participant_objects = []
            queue_objects = []
            queue_timestamps = []

            temporary_queue_close = now + timedelta(days=3650)

            for match, spec in zip(match_objects, match_specs):
                for index, player in enumerate(spec["players"]):
                    side_number = 1 if index < 5 else 2
                    state = active_state[player.pk]

                    rating_before = state["rating"]
                    rd_before = state["rd"]
                    volatility_before = state["volatility"]

                    change = self.decimal_value(
                        rng.uniform(4, 18)
                    )

                    if side_number == spec["winner_side"]:
                        rating_after = rating_before + change
                    else:
                        rating_after = rating_before - change

                    rd_after = max(
                        Decimal("25.000"),
                        rd_before - self.decimal_value(
                            rng.uniform(0.5, 3)
                        )
                    )

                    volatility_after = volatility_before

                    participant_objects.append(
                        MatchParticipant(
                            match=match,
                            player=player,
                            side_number=side_number,
                            rating_before=rating_before,
                            rating_deviation_before=rd_before,
                            volatility_before=volatility_before,
                            rating_after=rating_after,
                            rating_deviation_after=rd_after,
                            volatility_after=volatility_after,
                        )
                    )

                    queued_at = spec["created_at"] - timedelta(
                        minutes=rng.randint(2, 15)
                    )

                    queue_objects.append(
                        QueueEntry(
                            player=player,
                            region=spec["region"],
                            rating_at_entry=rating_before,
                            max_ping_ms=rng.randint(15, 180),
                            status=QueueEntry.Status.MATCHED,
                            closed_at=temporary_queue_close,
                            match=match,
                        )
                    )

                    queue_timestamps.append((
                        queued_at,
                        spec["created_at"]
                    ))

                    state["rating"] = rating_after
                    state["rd"] = rd_after
                    state["volatility"] = volatility_after

            MatchParticipant.objects.bulk_create(
                participant_objects,
                batch_size=1000
            )

            QueueEntry.objects.bulk_create(
                queue_objects,
                batch_size=1000
            )

            # Restore historical queue timestamps

            for entry, timestamps in zip(
                queue_objects,
                queue_timestamps
            ):
                entry.queued_at = timestamps[0]
                entry.closed_at = timestamps[1]

            QueueEntry.objects.bulk_update(
                queue_objects,
                ["queued_at", "closed_at"],
                batch_size=1000
            )

            # Update active season ratings after matches

            active_stats_objects = []

            for player in players:
                state = active_state[player.pk]
                stats = active_stats[player.pk]

                stats.rating = state["rating"]
                stats.rating_deviation = state["rd"]
                stats.volatility = state["volatility"]

                active_stats_objects.append(stats)

            PlayerSeasonStats.objects.bulk_update(
                active_stats_objects,
                [
                    "rating",
                    "rating_deviation",
                    "volatility",
                ],
                batch_size=1000
            )

            # Player rank history

            history_objects = []
            history_timestamps = []

            for season in seasons:
                history_start = self.datetime_at(
                    season.start_date
                )

                history_end = self.datetime_at(
                    season.end_date,
                    end_of_day=True
                )

                for player in players:
                    if season.pk == active_season.pk:
                        values = active_state[player.pk]
                        history_limit = min(now, history_end)
                    else:
                        values = season_values[
                            (player.pk, season.pk)
                        ]
                        history_limit = history_end

                    rank = self.find_rank(
                        values["rating"],
                        ranks
                    )

                    achieved_at = self.random_datetime(
                        rng,
                        history_start,
                        history_limit
                    )

                    ended_at = (
                        history_end
                        if season.status == "COMPLETED"
                        else None
                    )

                    history_objects.append(
                        PlayerRankHistory(
                            player=player,
                            season=season,
                            rank=rank,
                        )
                    )

                    history_timestamps.append((
                        achieved_at,
                        ended_at
                    ))

            PlayerRankHistory.objects.bulk_create(
                history_objects,
                batch_size=1000
            )

            for history, timestamps in zip(
                history_objects,
                history_timestamps
            ):
                history.achieved_at = timestamps[0]
                history.ended_at = timestamps[1]

            PlayerRankHistory.objects.bulk_update(
                history_objects,
                ["achieved_at", "ended_at"],
                batch_size=1000
            )

            # Penalties

            penalty_objects = []
            penalty_timestamps = []

            issue_end = now - timedelta(minutes=1)
            temporary_expiration = now + timedelta(days=3650)

            for _ in range(1000):
                issued_at = self.random_datetime(
                    rng,
                    earliest_match,
                    issue_end
                )

                expires_at = (
                    None
                    if rng.random() < 0.15
                    else issued_at + timedelta(
                        days=rng.choice([1, 3, 7, 14, 30, 90])
                    )
                )

                match = (
                    rng.choice(match_objects)
                    if rng.random() < 0.8
                    else None
                )

                penalty_objects.append(
                    Penalty(
                        player=rng.choice(players),
                        match=match,
                        issued_by=rng.choice(moderators),
                        reason=rng.choice(reasons),
                        expires_at=temporary_expiration,
                    )
                )

                penalty_timestamps.append((
                    issued_at,
                    expires_at
                ))

            Penalty.objects.bulk_create(
                penalty_objects,
                batch_size=1000
            )

            for penalty, timestamps in zip(
                penalty_objects,
                penalty_timestamps
            ):
                penalty.issued_at = timestamps[0]
                penalty.expires_at = timestamps[1]

            Penalty.objects.bulk_update(
                penalty_objects,
                ["issued_at", "expires_at"],
                batch_size=1000
            )

        self.stdout.write(
            self.style.SUCCESS("Game data generated successfully")
        )

        self.stdout.write(f"Players: {len(players)}")
        self.stdout.write(
            f"PlayerSeasonStats: {len(stats_objects)}"
        )
        self.stdout.write(
            f"PlayerRankHistory: {len(history_objects)}"
        )
        self.stdout.write(f"Matches: {len(match_objects)}")
        self.stdout.write(
            f"MatchSide: {len(side_objects)}"
        )
        self.stdout.write(
            f"MatchParticipant: {len(participant_objects)}"
        )
        self.stdout.write(
            f"QueueEntry: {len(queue_objects)}"
        )
        self.stdout.write(
            f"Penalty: {len(penalty_objects)}"
        )
