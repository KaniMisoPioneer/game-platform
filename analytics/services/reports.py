from django.db import connection


def fetch_all(sql, params=()):
    """Выполняет параметризованный SQL-запрос и возвращает словари."""
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        columns = [column[0] for column in cursor.description]
        return [
            dict(zip(columns, row))
            for row in cursor.fetchall()
        ]


def get_player_report(season_id, search="", min_matches=0, limit=50):
    """Статистика игроков за выбранный сезон."""
    limit = max(1, min(int(limit), 100))
    search_pattern = f"%{search.strip()}%"

    sql = """
        WITH player_report AS (
            SELECT
                p.player_id,
                p.username,
                COALESCE(profile.display_name, p.username) AS display_name,
                stats.rating_mu,
                stats.rating_sigma,
                stats.rating_mu - 3 * stats.rating_sigma
                    AS conservative_rating,

                COUNT(m.match_id) AS matches_played,

                COUNT(m.match_id) FILTER (
                    WHERE m.winner_side = mp.side_number
                ) AS wins,

                COUNT(m.match_id) FILTER (
                    WHERE m.winner_side IS NOT NULL
                    AND m.winner_side <> mp.side_number
                ) AS losses,

                COUNT(m.match_id) FILTER (
                    WHERE m.winner_side IS NULL
                ) AS draws,

                ROUND(
                    AVG(mp.rating_mu_after - mp.rating_mu_before)
                    FILTER (
                        WHERE m.match_id IS NOT NULL
                        AND mp.rating_mu_before IS NOT NULL
                        AND mp.rating_mu_after IS NOT NULL
                    ),
                    3
                ) AS avg_rating_change

            FROM player_season_stats stats
            JOIN player p
                ON p.player_id = stats.player_id

            LEFT JOIN player_profile profile
                ON profile.player_id = p.player_id

            LEFT JOIN match_participant mp
                ON mp.player_id = p.player_id

            LEFT JOIN "match" m
                ON m.match_id = mp.match_id
                AND m.season_id = stats.season_id
                AND m.status = 'COMPLETED'

            WHERE stats.season_id = %s
                AND (
                    p.username ILIKE %s
                    OR COALESCE(profile.display_name, p.username) ILIKE %s
                )

            GROUP BY
                p.player_id,
                p.username,
                profile.display_name,
                stats.rating_mu,
                stats.rating_sigma

            HAVING COUNT(m.match_id) >= %s
        )

        SELECT *,
            ROUND(
                (100.0 * wins / NULLIF(wins + losses, 0))::numeric,
                2
            ) AS win_rate
        FROM player_report
        ORDER BY conservative_rating DESC
        LIMIT %s
    """

    return fetch_all(
        sql,
        (season_id, search_pattern, search_pattern, min_matches, limit)
    )


def get_leaderboard(season_id, limit=20):
    """Таблица лидеров сезона с оконной функцией RANK()."""
    limit = max(1, min(int(limit), 100))

    sql = """
        SELECT
            p.player_id,
            p.username,
            COALESCE(profile.display_name, p.username) AS display_name,
            stats.rating_mu,
            stats.rating_sigma,
            stats.rating_mu - 3 * stats.rating_sigma
                AS conservative_rating,

            RANK() OVER (
                ORDER BY stats.rating_mu - 3 * stats.rating_sigma DESC
            ) AS position

        FROM player_season_stats stats
        JOIN player p
            ON p.player_id = stats.player_id

        LEFT JOIN player_profile profile
            ON profile.player_id = p.player_id

        WHERE stats.season_id = %s

        ORDER BY conservative_rating DESC
        LIMIT %s
    """

    return fetch_all(sql, (season_id, limit))


def get_player_match_history(player_id, season_id, limit=20):
    """История матчей игрока с использованием LAG()."""
    limit = max(1, min(int(limit), 100))

    sql = """
        WITH history AS (
            SELECT
                m.match_id,
                m.ended_at,
                m.winner_side,
                mp.side_number,
                mp.rating_mu_before,
                mp.rating_mu_after,

                LAG(mp.rating_mu_after) OVER (
                    ORDER BY m.ended_at, m.match_id
                ) AS previous_rating_mu

            FROM match_participant mp
            JOIN "match" m
                ON m.match_id = mp.match_id

            WHERE mp.player_id = %s
                AND m.season_id = %s
                AND m.status = 'COMPLETED'
        )

        SELECT
            match_id,
            ended_at,
            CASE
                WHEN winner_side IS NULL THEN 'DRAW'
                WHEN winner_side = side_number THEN 'WIN'
                ELSE 'LOSS'
            END AS result,

            rating_mu_before,
            rating_mu_after,

            ROUND(
                (rating_mu_after - rating_mu_before)::numeric, 3
            ) AS rating_change,

            ROUND(
                (rating_mu_after - previous_rating_mu)::numeric, 3
            ) AS difference_from_previous_match

        FROM history
        ORDER BY ended_at DESC, match_id DESC
        LIMIT %s
    """

    return fetch_all(sql, (player_id, season_id, limit))


def get_season_summary(season_id):
    """Сводная статистика матчей выбранного сезона."""
    sql = """
        SELECT
            s.season_id,
            s.name AS season_name,

            COUNT(m.match_id) FILTER (
                WHERE m.status = 'COMPLETED'
            ) AS completed_matches,

            COUNT(m.match_id) FILTER (
                WHERE m.status = 'IN_PROGRESS'
            ) AS active_matches,

            COUNT(m.match_id) FILTER (
                WHERE m.status = 'SCHEDULED'
            ) AS scheduled_matches,

            COUNT(m.match_id) FILTER (
                WHERE m.status = 'CANCELLED'
            ) AS cancelled_matches,

            ROUND(
                (
                    AVG(
                        EXTRACT(
                            EPOCH FROM (m.ended_at - m.started_at)
                        ) / 60.0
                    ) FILTER (
                        WHERE m.status = 'COMPLETED'
                        AND m.started_at IS NOT NULL
                        AND m.ended_at IS NOT NULL
                    )
                )::numeric,
                2
            ) AS avg_match_duration_minutes

        FROM season s
        LEFT JOIN "match" m
            ON m.season_id = s.season_id

        WHERE s.season_id = %s

        GROUP BY s.season_id, s.name
    """

    return fetch_all(sql, (season_id,))


def get_daily_match_activity(season_id, date_from, date_to):
    """Количество завершённых матчей за каждый день периода."""
    if date_from > date_to:
        raise ValueError("Начальная дата позже конечной.")

    sql = """
        SELECT
            m.ended_at::date AS match_date,

            COUNT(*) AS completed_matches,

            COUNT(*) FILTER (
                WHERE m.winner_side = 1
            ) AS side_1_wins,

            COUNT(*) FILTER (
                WHERE m.winner_side = 2
            ) AS side_2_wins,

            COUNT(*) FILTER (
                WHERE m.winner_side IS NULL
            ) AS draws

        FROM "match" m

        WHERE m.season_id = %s
            AND m.status = 'COMPLETED'
            AND m.ended_at::date BETWEEN %s AND %s

        GROUP BY m.ended_at::date
        ORDER BY match_date
    """

    return fetch_all(sql, (season_id, date_from, date_to))

def get_player_streaks(player_id, season_id):
    """Текущая и максимальные серии побед и поражений игрока."""

    sql = """
        WITH RECURSIVE ordered_matches AS (
            SELECT
                ROW_NUMBER() OVER (
                    ORDER BY m.ended_at, m.match_id
                ) AS rn,

                CASE
                    WHEN m.winner_side IS NULL THEN 'DRAW'
                    WHEN m.winner_side = mp.side_number THEN 'WIN'
                    ELSE 'LOSS'
                END AS result

            FROM match_participant mp
            JOIN "match" m
                ON m.match_id = mp.match_id

            WHERE mp.player_id = %s
                AND m.season_id = %s
                AND m.status = 'COMPLETED'
        ),

        streaks AS (
            SELECT
                rn,
                result,
                result AS current_result,

                CASE
                    WHEN result IN ('WIN', 'LOSS') THEN 1
                    ELSE 0
                END AS current_streak,

                CASE WHEN result = 'WIN' THEN 1 ELSE 0 END
                    AS max_win_streak,

                CASE WHEN result = 'LOSS' THEN 1 ELSE 0 END
                    AS max_loss_streak

            FROM ordered_matches
            WHERE rn = 1

            UNION ALL

            SELECT
                next_match.rn,
                next_match.result,
                next_match.result,

                CASE
                    WHEN next_match.result = streaks.current_result
                        AND next_match.result IN ('WIN', 'LOSS')
                    THEN streaks.current_streak + 1

                    WHEN next_match.result IN ('WIN', 'LOSS')
                    THEN 1

                    ELSE 0
                END,

                GREATEST(
                    streaks.max_win_streak,
                    CASE
                        WHEN next_match.result = 'WIN'
                            AND streaks.current_result = 'WIN'
                        THEN streaks.current_streak + 1
                        WHEN next_match.result = 'WIN' THEN 1
                        ELSE 0
                    END
                ),

                GREATEST(
                    streaks.max_loss_streak,
                    CASE
                        WHEN next_match.result = 'LOSS'
                            AND streaks.current_result = 'LOSS'
                        THEN streaks.current_streak + 1
                        WHEN next_match.result = 'LOSS' THEN 1
                        ELSE 0
                    END
                )

            FROM streaks
            JOIN ordered_matches next_match
                ON next_match.rn = streaks.rn + 1
        )

        SELECT
            current_result,
            current_streak,
            max_win_streak,
            max_loss_streak

        FROM streaks
        ORDER BY rn DESC
        LIMIT 1
    """

    result = fetch_all(sql, (player_id, season_id))
    return result[0] if result else None

def refresh_player_analytics():
    """Обновляет материализованное представление аналитики."""
    if not connection.get_autocommit():
        raise RuntimeError(
            "Обновление представления нельзя выполнять внутри транзакции."
        )

    with connection.cursor() as cursor:
        cursor.execute(
            "REFRESH MATERIALIZED VIEW CONCURRENTLY "
            "mv_player_season_analytics"
        )

def get_match_result_distribution(season_id):
    """Распределение результатов завершённых матчей сезона."""
    sql = """
        SELECT
            COUNT(*) FILTER (
                WHERE winner_side = 1
            ) AS side_1_wins,

            COUNT(*) FILTER (
                WHERE winner_side = 2
            ) AS side_2_wins,

            COUNT(*) FILTER (
                WHERE winner_side IS NULL
            ) AS draws

        FROM "match"
        WHERE season_id = %s
            AND status = 'COMPLETED'
    """

    result = fetch_all(sql, (season_id,))
    return result[0]