
from django.db import models
from django.db.models import F, Q

from accounts.models import Player
from teams.models import Team


class Tournament(models.Model):
    class Format(models.TextChoices):
        SINGLE_ELIMINATION = "SINGLE_ELIMINATION", "Single Elimination"
        DOUBLE_ELIMINATION = "DOUBLE_ELIMINATION", "Double Elimination"

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Черновик"
        REGISTRATION_OPEN = "REGISTRATION_OPEN", "Регистрация открыта"
        REGISTRATION_CLOSED = "REGISTRATION_CLOSED", "Регистрация закрыта"
        IN_PROGRESS = "IN_PROGRESS", "Проводится"
        COMPLETED = "COMPLETED", "Завершён"
        CANCELLED = "CANCELLED", "Отменён"

    tournament_id = models.BigAutoField(primary_key=True)
    name = models.CharField(max_length=100, unique=True)
    format = models.CharField(max_length=20, choices=Format.choices)
    prize_pool = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    registration_starts_at = models.DateTimeField()
    registration_ends_at = models.DateTimeField()
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT
    )
    created_by = models.ForeignKey(
        Player,
        on_delete=models.PROTECT,
        related_name="created_tournaments"
    )

    class Meta:
        db_table = "tournament"
        constraints = [
            models.CheckConstraint(
                condition=Q(prize_pool__gte=0),
                name="ck_tournament_prize_nonnegative"
            ),
            models.CheckConstraint(
                condition=Q(registration_ends_at__gte=F("registration_starts_at")),
                name="ck_tournament_registration_dates"
            ),
            models.CheckConstraint(
                condition=Q(starts_at__gte=F("registration_ends_at")),
                name="ck_tournament_start_date"
            ),
            models.CheckConstraint(
                condition=(
                    Q(ends_at__isnull=True) |
                    Q(ends_at__gte=F("starts_at"))
                ),
                name="ck_tournament_end_date"
            )
        ]
        ordering = ["-starts_at"]

    def __str__(self):
        return self.name


class TournamentRegistration(models.Model):
    class Status(models.TextChoices):
        REGISTERED = "REGISTERED", "Зарегистрирована"
        WITHDRAWN = "WITHDRAWN", "Отозвана"
        DISQUALIFIED = "DISQUALIFIED", "Дисквалифицирована"

    registration_id = models.BigAutoField(primary_key=True)
    tournament = models.ForeignKey(
        Tournament,
        on_delete=models.CASCADE,
        related_name="registrations"
    )
    team = models.ForeignKey(
        Team,
        on_delete=models.PROTECT,
        related_name="tournament_registrations"
    )
    seed = models.PositiveSmallIntegerField(null=True, blank=True)
    status = models.CharField(
        max_length=15,
        choices=Status.choices,
        default=Status.REGISTERED
    )
    registered_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tournament_registration"
        constraints = [
            models.UniqueConstraint(
                fields=["tournament", "team"],
                name="uq_tournament_team"
            ),
            models.UniqueConstraint(
                fields=["tournament", "seed"],
                condition=Q(seed__isnull=False),
                name="uq_tournament_seed"
            ),
            models.CheckConstraint(
                condition=Q(seed__isnull=True) | Q(seed__gt=0),
                name="ck_registration_seed_positive"
            )
        ]
        ordering = ["seed", "registered_at"]

    def __str__(self):
        return f"{self.team.name} — {self.tournament.name}"


class TournamentRegistrationParticipant(models.Model):
    registration = models.ForeignKey(
        TournamentRegistration,
        on_delete=models.CASCADE,
        related_name="participants"
    )
    player = models.ForeignKey(
        Player,
        on_delete=models.PROTECT,
        related_name="tournament_registrations"
    )
    member_role = models.CharField(
        max_length=10,
        choices=[
            ("CAPTAIN", "Капитан"),
            ("MEMBER", "Участник")
        ],
        null=True,
        blank=True
    )

    class Meta:
        db_table = "tournament_registration_participant"
        constraints = [
            models.UniqueConstraint(
                fields=["registration", "player"],
                name="uq_registration_player"
            )
        ]

    def __str__(self):
        return f"{self.player.username} — {self.registration}"


