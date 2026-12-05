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