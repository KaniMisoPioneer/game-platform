from django.db import models
from django.db.models import F, Q
from accounts.models import Player


class Season(models.Model):
    class Status(models.TextChoices):
        PLANNED = "PLANNED", "Запланирован"
        ACTIVE = "ACTIVE", "Активен"
        COMPLETED = "COMPLETED", "Завершён"

    season_id = models.AutoField(primary_key=True)
    name = models.CharField(max_length=80, unique=True)
    start_date = models.DateField()
    end_date = models.DateField()
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.PLANNED
    )

    class Meta:
        db_table = "season"
        constraints = [
            models.CheckConstraint(
                condition=Q(end_date__gte=F("start_date")),
                name="ck_season_dates"
            ),
            models.UniqueConstraint(
                fields=["status"],
                condition=Q(status="ACTIVE"),
                name="uq_one_active_season"
            )
        ]

    def __str__(self):
        return self.name


class Region(models.Model):
    region_id = models.SmallAutoField(primary_key=True)
    code = models.CharField(max_length=12, unique=True)
    name = models.CharField(max_length=60, unique=True)

    class Meta:
        db_table = "region"

    def __str__(self):
        return self.name


class PlayerSeasonStats(models.Model):
    player = models.ForeignKey(
        Player,
        on_delete=models.CASCADE,
        related_name="season_stats"
    )
    season = models.ForeignKey(
        "Season",
        on_delete=models.CASCADE,
        related_name="player_stats"
    )
    rating = models.DecimalField(max_digits=8, decimal_places=3)
    rating_deviation = models.DecimalField(max_digits=8, decimal_places=3)
    volatility = models.DecimalField(max_digits=8, decimal_places=6)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "player_season_stats"
        constraints = [
            models.UniqueConstraint(
                fields=["player", "season"],
                name="uq_player_season_stats"
            ),
            models.CheckConstraint(
                condition=Q(rating_deviation__gt=0),
                name="ck_player_stats_rd_positive"
            ),
            models.CheckConstraint(
                condition=Q(volatility__gt=0),
                name="ck_player_stats_volatility_positive"
            )
        ]

    def __str__(self):
        return f"{self.player.username} — {self.season.name}"


class RankTier(models.Model):
    rank_id = models.SmallAutoField(primary_key=True)
    name = models.CharField(max_length=40, unique=True)
    rank_order = models.PositiveSmallIntegerField(unique=True)
    min_rating = models.DecimalField(max_digits=8, decimal_places=3)
    max_rating = models.DecimalField(
        max_digits=8,
        decimal_places=3,
        null=True,
        blank=True
    )

    class Meta:
        db_table = "rank_tier"
        ordering = ["rank_order"]
        constraints = [
            models.CheckConstraint(
                condition=Q(max_rating__isnull=True) | Q(
                    max_rating__gte=F("min_rating")
                ),
                name="ck_rank_tier_rating_range"
            )
        ]

    def __str__(self):
        return self.name


class PlayerRankHistory(models.Model):
    rank_history_id = models.BigAutoField(primary_key=True)
    player = models.ForeignKey(
        Player,
        on_delete=models.CASCADE,
        related_name="rank_history"
    )
    season = models.ForeignKey(
        Season,
        on_delete=models.CASCADE,
        related_name="rank_history"
    )
    rank = models.ForeignKey(
        RankTier,
        on_delete=models.PROTECT,
        related_name="player_history"
    )
    achieved_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "player_rank_history"
        constraints = [
            models.UniqueConstraint(
                fields=["player", "season"],
                condition=Q(ended_at__isnull=True),
                name="uq_current_player_rank"
            ),
            models.CheckConstraint(
                condition=(
                    Q(ended_at__isnull=True) |
                    Q(ended_at__gte=F("achieved_at"))
                ),
                name="ck_player_rank_dates"
            )
        ]
        ordering = ["-achieved_at"]
        indexes = [
            models.Index(
                fields=["player", "-achieved_at"],
                name="ix_rank_player_date"
            )
        ]

    def __str__(self):
        return f"{self.player.username} — {self.rank.name}"


class Match(models.Model):
    class MatchType(models.TextChoices):
        RANKED = "RANKED", "Рейтинговый"
        TOURNAMENT = "TOURNAMENT", "Турнирный"

    class Status(models.TextChoices):
        SCHEDULED = "SCHEDULED", "Запланирован"
        IN_PROGRESS = "IN_PROGRESS", "Идёт"
        COMPLETED = "COMPLETED", "Завершён"
        CANCELLED = "CANCELLED", "Отменён"

    match_id = models.BigAutoField(primary_key=True)
    season = models.ForeignKey(
        Season,
        on_delete=models.PROTECT,
        related_name="matches"
    )
    region = models.ForeignKey(
        Region,
        on_delete=models.PROTECT,
        related_name="matches"
    )
    match_type = models.CharField(max_length=10, choices=MatchType.choices)
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.SCHEDULED
    )
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    winner_side = models.PositiveSmallIntegerField(null=True, blank=True)
    confirmed_by = models.ForeignKey(
        Player,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="confirmed_matches"
    )
    confirmed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "match"
        constraints = [
            models.CheckConstraint(
                condition=Q(winner_side__isnull=True) |
                          Q(winner_side__in=[1, 2]),
                name="ck_match_winner_side"
            ),
            models.CheckConstraint(
                condition=(
                    Q(ended_at__isnull=True) |
                    Q(started_at__isnull=False, ended_at__gte=F("started_at"))
                ),
                name="ck_match_dates"
            ),
            models.CheckConstraint(
                condition=(
                    Q(confirmed_by__isnull=True, confirmed_at__isnull=True) |
                    Q(confirmed_by__isnull=False, confirmed_at__isnull=False)
                ),
                name="ck_match_confirmation_pair"
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(status="SCHEDULED") |
                    Q(started_at__isnull=True, ended_at__isnull=True)
                ),
                name="ck_scheduled_match_dates"
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(status="IN_PROGRESS") |
                    Q(started_at__isnull=False, ended_at__isnull=True)
                ),
                name="ck_in_progress_match_dates"
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(status="COMPLETED") |
                    Q(
                        started_at__isnull=False,
                        ended_at__isnull=False,
                        winner_side__isnull=False,
                        confirmed_by__isnull=False,
                        confirmed_at__isnull=False,
                        confirmed_at__gte=F("ended_at")
                    )
                ),
                name="ck_completed_match_result"
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(status="CANCELLED") |
                    Q(
                        winner_side__isnull=True,
                        confirmed_by__isnull=True,
                        confirmed_at__isnull=True
                    )
                ),
                name="ck_cancelled_match_result"
            )
        ]
        indexes = [
            models.Index(
                fields=["season", "status", "-created_at"],
                name="ix_match_season_status_date"
            )
        ]

    def __str__(self):
        return f"Match #{self.match_id}"


class QueueEntry(models.Model):
    class Status(models.TextChoices):
        WAITING = "WAITING", "Ожидает"
        MATCHED = "MATCHED", "Матч найден"
        CANCELLED = "CANCELLED", "Отменена"
        EXPIRED = "EXPIRED", "Истекла"

    queue_entry_id = models.BigAutoField(primary_key=True)
    player = models.ForeignKey(
        Player,
        on_delete=models.CASCADE,
        related_name="queue_entries"
    )
    region = models.ForeignKey(
        Region,
        on_delete=models.PROTECT,
        related_name="queue_entries"
    )
    rating_at_entry = models.DecimalField(max_digits=8, decimal_places=3)
    max_ping_ms = models.PositiveIntegerField()
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.WAITING
    )
    queued_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    match = models.ForeignKey(
        Match,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="queue_entries"
    )

    class Meta:
        db_table = "queue_entry"
        constraints = [
            models.UniqueConstraint(
                fields=["player"],
                condition=Q(status="WAITING"),
                name="uq_player_waiting_queue"
            ),
            models.CheckConstraint(
                condition=Q(rating_at_entry__gt=0),
                name="ck_queue_rating_positive"
            ),
            models.CheckConstraint(
                condition=Q(max_ping_ms__gt=0),
                name="ck_queue_ping_positive"
            ),
            models.CheckConstraint(
                condition=(
                    Q(closed_at__isnull=True) |
                    Q(closed_at__gte=F("queued_at"))
                ),
                name="ck_queue_dates"
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        status="WAITING",
                        closed_at__isnull=True,
                        match__isnull=True
                    ) |
                    Q(
                        status="MATCHED",
                        closed_at__isnull=False,
                        match__isnull=False
                    ) |
                    Q(
                        status__in=["CANCELLED", "EXPIRED"],
                        closed_at__isnull=False,
                        match__isnull=True
                    )
                ),
                name="ck_queue_status_consistency"
            )
        ]
        ordering = ["queued_at"]
        indexes = [
            models.Index(
                fields=["region", "rating_at_entry", "queued_at"],
                condition=Q(status="WAITING"),
                name="ix_queue_wait_region_rate"
            )
        ]

    def __str__(self):
        return f"{self.player.username} — {self.status}"


class MatchTeam(models.Model):
    match = models.ForeignKey(
        Match,
        on_delete=models.CASCADE,
        related_name="sides"
    )
    side_number = models.PositiveSmallIntegerField()
    team = models.ForeignKey(
        "teams.Team",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="match_sides"
    )

    class Meta:
        db_table = "match_team"
        constraints = [
            models.UniqueConstraint(
                fields=["match", "side_number"],
                name="uq_match_side"
            ),
            models.CheckConstraint(
                condition=Q(side_number__in=[1, 2]),
                name="ck_match_team_side"
            )
        ]

    def __str__(self):
        return f"Match #{self.match_id}, side {self.side_number}"


class MatchParticipant(models.Model):
    match = models.ForeignKey(
        Match,
        on_delete=models.CASCADE,
        related_name="participants"
    )
    player = models.ForeignKey(
        Player,
        on_delete=models.PROTECT,
        related_name="match_participations"
    )
    side_number = models.PositiveSmallIntegerField()

    rating_before = models.DecimalField(
        max_digits=8, decimal_places=3,
        null=True, blank=True
    )
    rating_deviation_before = models.DecimalField(
        max_digits=8, decimal_places=3,
        null=True, blank=True
    )
    volatility_before = models.DecimalField(
        max_digits=8, decimal_places=6,
        null=True, blank=True
    )

    rating_after = models.DecimalField(
        max_digits=8, decimal_places=3,
        null=True, blank=True
    )
    rating_deviation_after = models.DecimalField(
        max_digits=8, decimal_places=3,
        null=True, blank=True
    )
    volatility_after = models.DecimalField(
        max_digits=8, decimal_places=6,
        null=True, blank=True
    )

    class Meta:
        db_table = "match_participant"
        constraints = [
            models.UniqueConstraint(
                fields=["match", "player"],
                name="uq_match_participant"
            ),
            models.CheckConstraint(
                condition=Q(side_number__in=[1, 2]),
                name="ck_match_participant_side"
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        rating_before__isnull=True,
                        rating_deviation_before__isnull=True,
                        volatility_before__isnull=True
                    ) |
                    Q(
                        rating_before__isnull=False,
                        rating_deviation_before__isnull=False,
                        volatility_before__isnull=False
                    )
                ),
                name="ck_match_rating_before_complete"
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        rating_after__isnull=True,
                        rating_deviation_after__isnull=True,
                        volatility_after__isnull=True
                    ) |
                    Q(
                        rating_after__isnull=False,
                        rating_deviation_after__isnull=False,
                        volatility_after__isnull=False
                    )
                ),
                name="ck_match_rating_after_complete"
            ),
            models.CheckConstraint(
                condition=(
                    Q(rating_deviation_before__isnull=True) |
                    Q(rating_deviation_before__gt=0)
                ),
                name="ck_match_rd_before_positive"
            ),
            models.CheckConstraint(
                condition=(
                    Q(volatility_before__isnull=True) |
                    Q(volatility_before__gt=0)
                ),
                name="ck_match_volatility_before_positive"
            ),
            models.CheckConstraint(
                condition=(
                    Q(rating_deviation_after__isnull=True) |
                    Q(rating_deviation_after__gt=0)
                ),
                name="ck_match_rd_after_positive"
            ),
            models.CheckConstraint(
                condition=(
                    Q(volatility_after__isnull=True) |
                    Q(volatility_after__gt=0)
                ),
                name="ck_match_volatility_after_positive"
            )
        ]

    def __str__(self):
        return f"{self.player.username} — Match #{self.match_id}"


class Penalty(models.Model):
    penalty_id = models.BigAutoField(primary_key=True)
    player = models.ForeignKey(
        Player,
        on_delete=models.PROTECT,
        related_name="penalties"
    )
    match = models.ForeignKey(
        Match,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="penalties"
    )
    issued_by = models.ForeignKey(
        Player,
        on_delete=models.PROTECT,
        related_name="issued_penalties"
    )
    reason = models.TextField()
    issued_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "penalty"
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(expires_at__isnull=True) |
                    Q(expires_at__gte=F("issued_at"))
                ),
                name="ck_penalty_dates"
            )
        ]
        ordering = ["-issued_at"]
        indexes = [
            models.Index(
                fields=["player", "-issued_at"],
                name="ix_penalty_player_date"
            )
        ]

    def __str__(self):
        return f"Penalty #{self.penalty_id}: {self.player.username}"
