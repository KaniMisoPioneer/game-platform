from django.db import connection


def refresh_player_season_analytics():
    """Обновляет материализованную аналитику игроков по сезонам."""
    with connection.cursor() as cursor:
        cursor.execute(
            "REFRESH MATERIALIZED VIEW CONCURRENTLY "
            "mv_player_season_analytics"
        )
