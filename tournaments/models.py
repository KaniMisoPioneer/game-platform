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
        indexes = [
            models.Index(
                fields=["tournament", "status"],
                name="ix_reg_tournament_status"
            )
        ]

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


class TournamentMatch(models.Model):
    class BracketType(models.TextChoices):
        UPPER = "UPPER", "Верхняя сетка"
        LOWER = "LOWER", "Нижняя сетка"
        FINAL = "FINAL", "Финал"

    tournament_match_id = models.BigAutoField(primary_key=True)
    tournament = models.ForeignKey(
        Tournament,
        on_delete=models.CASCADE,
        related_name="bracket_matches"
    )
    match = models.OneToOneField(
        "game.Match",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tournament_match"
    )
    round_number = models.PositiveSmallIntegerField()
    position_number = models.PositiveSmallIntegerField()
    bracket_type = models.CharField(
        max_length=5,
        choices=BracketType.choices,
        default=BracketType.UPPER
    )

    class Meta:
        db_table = "tournament_match"
        constraints = [
            models.UniqueConstraint(
                fields=[
                    "tournament",
                    "bracket_type",
                    "round_number",
                    "position_number"
                ],
                name="uq_tournament_bracket_position"
            ),
            models.CheckConstraint(
                condition=Q(round_number__gt=0),
                name="ck_tournament_match_round"
            ),
            models.CheckConstraint(
                condition=Q(position_number__gt=0),
                name="ck_tournament_match_position"
            )
        ]
        ordering = ["bracket_type", "round_number", "position_number"]

    def __str__(self):
        return (
            f"{self.tournament.name}: "
            f"{self.bracket_type}, round {self.round_number}"
        )


class TournamentMatchRoute(models.Model):
    class Outcome(models.TextChoices):
        WINNER = "WINNER", "Победитель"
        LOSER = "LOSER", "Проигравший"

    source_tournament_match = models.ForeignKey(
        TournamentMatch,
        on_delete=models.CASCADE,
        related_name="outgoing_routes"
    )
    outcome = models.CharField(max_length=6, choices=Outcome.choices)
    target_tournament_match = models.ForeignKey(
        TournamentMatch,
        on_delete=models.CASCADE,
        related_name="incoming_routes"
    )
    target_side_number = models.PositiveSmallIntegerField()

    class Meta:
        db_table = "tournament_match_route"
        constraints = [
            models.UniqueConstraint(
                fields=["source_tournament_match", "outcome"],
                name="uq_tournament_match_outcome"
            ),
            models.CheckConstraint(
                condition=Q(target_side_number__in=[1, 2]),
                name="ck_tournament_route_target_side"
            ),
            models.CheckConstraint(
                condition=~Q(
                    source_tournament_match=F("target_tournament_match")
                ),
                name="ck_tournament_route_not_self"
            ),
            models.UniqueConstraint(
                fields=["target_tournament_match", "target_side_number"],
                name="uq_tournament_route_target"
            )
        ]

    def __str__(self):
        return (
            f"Match #{self.source_tournament_match_id} "
            f"({self.outcome}) -> "
            f"Match #{self.target_tournament_match_id}"
        )
