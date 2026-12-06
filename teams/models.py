from django.db import models
from accounts.models import Player
from django.db.models import Q


class Team(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Активна"
        DISBANDED = "DISBANDED", "Распущена"

    team_id = models.BigAutoField(primary_key=True)
    name = models.CharField(max_length=60, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.ACTIVE
    )

    class Meta:
        db_table = "team"
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=["ACTIVE", "DISBANDED"]),
                name="ck_team_status"
            )
        ]

    def __str__(self):
        return self.name


class TeamMembership(models.Model):
    class MemberRole(models.TextChoices):
        CAPTAIN = "CAPTAIN", "Капитан"
        MEMBER = "MEMBER", "Участник"

    membership_id = models.BigAutoField(primary_key=True)
    team = models.ForeignKey(
        Team,
        on_delete=models.PROTECT,
        related_name="memberships"
    )
    player = models.ForeignKey(
        Player,
        on_delete=models.PROTECT,
        related_name="team_memberships"
    )
    member_role = models.CharField(
        max_length=10,
        choices=MemberRole.choices,
        default=MemberRole.MEMBER
    )
    joined_at = models.DateTimeField(auto_now_add=True)
    left_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "team_membership"
        constraints = [
            models.UniqueConstraint(
                fields=["player"],
                condition=models.Q(left_at__isnull=True),
                name="uq_player_active_team"
            ),
            models.UniqueConstraint(
                fields=["team"],
                condition=models.Q(
                    member_role="CAPTAIN",
                    left_at__isnull=True
                ),
                name="uq_team_active_captain"
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(left_at__isnull=True) |
                    models.Q(left_at__gte=models.F("joined_at"))
                ),
                name="ck_team_membership_dates"
            ),
            models.CheckConstraint(
                condition=Q(member_role__in=["CAPTAIN", "MEMBER"]),
                name="ck_team_member_role"
            )
        ]
        ordering = ["joined_at"]
        indexes = [
            models.Index(
                fields=["team"],
                condition=Q(left_at__isnull=True),
                name="ix_team_active_members"
            )
        ]

    def __str__(self):
        return f"{self.player.username} — {self.team.name}"