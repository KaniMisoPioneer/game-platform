from datetime import date
from django.db import migrations


def seed_reference_data(apps, schema_editor):
    db = schema_editor.connection.alias

    Role = apps.get_model("accounts", "Role")
    Region = apps.get_model("game", "Region")
    RankTier = apps.get_model("game", "RankTier")
    Season = apps.get_model("game", "Season")

    roles = [
        ("PLAYER", "Обычный игрок"),
        ("MODERATOR", "Модератор сервиса"),
        ("ADMINISTRATOR", "Администратор сервиса"),
    ]

    for name, description in roles:
        Role.objects.using(db).update_or_create(
            name=name,
            defaults={"description": description}
        )

    regions = [
        ("EU", "Европа"),
        ("CIS", "СНГ"),
        ("NA", "Северная Америка"),
        ("ASIA", "Азия"),
    ]

    for code, name in regions:
        Region.objects.using(db).update_or_create(
            code=code,
            defaults={"name": name}
        )

    ranks = [
        ("Iron", 1, "0.000", "999.999"),
        ("Bronze", 2, "1000.000", "1199.999"),
        ("Silver", 3, "1200.000", "1399.999"),
        ("Gold", 4, "1400.000", "1599.999"),
        ("Platinum", 5, "1600.000", "1799.999"),
        ("Diamond", 6, "1800.000", "1999.999"),
        ("Master", 7, "2000.000", None),
    ]

    for name, order, minimum, maximum in ranks:
        RankTier.objects.using(db).update_or_create(
            name=name,
            defaults={
                "rank_order": order,
                "min_rating": minimum,
                "max_rating": maximum,
            }
        )

    seasons = [
        (
            "Season 1 — 2026",
            date(2026, 1, 1),
            date(2026, 3, 31),
            "COMPLETED",
        ),
        (
            "Season 2 — 2026",
            date(2026, 4, 1),
            date(2026, 6, 30),
            "COMPLETED",
        ),
        (
            "Season 3 — 2026",
            date(2026, 7, 1),
            date(2026, 9, 30),
            "COMPLETED",
        ),
        (
            "Season 4 — 2026",
            date(2026, 10, 1),
            date(2026, 12, 31),
            "ACTIVE",
        ),
        (
            "Season 1 — 2027",
            date(2027, 1, 1),
            date(2027, 3, 31),
            "PLANNED",
        ),
    ]

    for name, start_date, end_date, status in seasons:
        Season.objects.using(db).update_or_create(
            name=name,
            defaults={
                "start_date": start_date,
                "end_date": end_date,
                "status": status,
            }
        )


def reverse_reference_data(apps, schema_editor):
    db = schema_editor.connection.alias

    Role = apps.get_model("accounts", "Role")
    PlayerRole = apps.get_model("accounts", "PlayerRole")

    Region = apps.get_model("game", "Region")
    QueueEntry = apps.get_model("game", "QueueEntry")
    Match = apps.get_model("game", "Match")

    RankTier = apps.get_model("game", "RankTier")
    PlayerRankHistory = apps.get_model("game", "PlayerRankHistory")

    Season = apps.get_model("game", "Season")
    PlayerSeasonStats = apps.get_model("game", "PlayerSeasonStats")

    for name in ["Season 1 — 2026", "Season 2 — 2026",
                 "Season 3 — 2026", "Season 4 — 2026",
                 "Season 1 — 2027"]:
        season = Season.objects.using(db).filter(name=name).first()

        if season and not (
            Match.objects.using(db).filter(season_id=season.pk).exists()
            or PlayerSeasonStats.objects.using(db).filter(
                season_id=season.pk
            ).exists()
            or PlayerRankHistory.objects.using(db).filter(
                season_id=season.pk
            ).exists()
        ):
            season.delete()

    for code in ["EU", "CIS", "NA", "ASIA"]:
        region = Region.objects.using(db).filter(code=code).first()

        if region and not (
            Match.objects.using(db).filter(region_id=region.pk).exists()
            or QueueEntry.objects.using(db).filter(
                region_id=region.pk
            ).exists()
        ):
            region.delete()

    for name in [
        "Iron", "Bronze", "Silver", "Gold",
        "Platinum", "Diamond", "Master"
    ]:
        rank = RankTier.objects.using(db).filter(name=name).first()

        if rank and not PlayerRankHistory.objects.using(db).filter(
            rank_id=rank.pk
        ).exists():
            rank.delete()

    for name in ["PLAYER", "MODERATOR", "ADMINISTRATOR"]:
        role = Role.objects.using(db).filter(name=name).first()

        if role and not PlayerRole.objects.using(db).filter(
            role_id=role.pk
        ).exists():
            role.delete()


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0002_playerprofile_role_playerrole"),
        ("game", "0002_match_integrity_triggers"),
    ]

    operations = [
        migrations.RunPython(
            seed_reference_data,
            reverse_reference_data
        ),
    ]
