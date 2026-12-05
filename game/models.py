
from django.db import models
from django.db.models import F, Q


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
