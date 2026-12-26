from django.db import migrations


CREATE_VIEW = """
CREATE MATERIALIZED VIEW mv_player_season_analytics AS
SELECT
    stats.season_id,
    stats.player_id,
    p.username,
    COALESCE(profile.display_name, p.username) AS display_name,

    stats.rating_mu,
    stats.rating_sigma,
    stats.rating_mu - 3 * stats.rating_sigma AS conservative_rating,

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
        (
            100.0 * COUNT(m.match_id) FILTER (
                WHERE m.winner_side = mp.side_number
            )
            / NULLIF(
                COUNT(m.match_id) FILTER (
                    WHERE m.winner_side IS NOT NULL
                ),
                0
            )
        )::numeric,
        2
    ) AS win_rate,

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

GROUP BY
    stats.season_id,
    stats.player_id,
    p.username,
    profile.display_name,
    stats.rating_mu,
    stats.rating_sigma;


CREATE UNIQUE INDEX uq_mv_player_season_analytics
ON mv_player_season_analytics (season_id, player_id);


CREATE INDEX ix_mv_player_analytics_rating
ON mv_player_season_analytics (season_id, conservative_rating DESC);
"""


DROP_VIEW = """
DROP MATERIALIZED VIEW IF EXISTS mv_player_season_analytics;
"""


class Migration(migrations.Migration):

    dependencies = [
        ("game", "0006_remove_match_ck_completed_match_result_and_more"),
        ("accounts", "0003_player_groups_player_is_superuser_and_more"),
    ]

    operations = [
        migrations.RunSQL(
            sql=CREATE_VIEW,
            reverse_sql=DROP_VIEW,
        ),
    ]
