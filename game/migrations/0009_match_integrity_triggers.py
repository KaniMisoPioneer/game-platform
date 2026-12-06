from django.db import migrations


FORWARD_SQL = """
-- Проверка наличия у игрока прав модератора или администратора.
CREATE OR REPLACE FUNCTION player_has_moderation_role(p_player_id BIGINT)
RETURNS BOOLEAN
LANGUAGE SQL
STABLE
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM player_role pr
        JOIN "role" r ON r.role_id = pr.role_id
        WHERE pr.player_id = p_player_id
          AND r.name IN ('MODERATOR', 'ADMINISTRATOR')
    );
$$;


-- Проверка полномочий пользователя, подтверждающего результат.
CREATE OR REPLACE FUNCTION enforce_match_confirmation_role()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF NEW.confirmed_by_id IS NOT NULL
       AND NOT player_has_moderation_role(NEW.confirmed_by_id)
    THEN
        RAISE EXCEPTION
            'Only moderators and administrators can confirm match results';
    END IF;

    RETURN NEW;
END;
$$;


CREATE TRIGGER trg_match_confirmation_role
BEFORE INSERT OR UPDATE OF confirmed_by_id
ON "match"
FOR EACH ROW
EXECUTE FUNCTION enforce_match_confirmation_role();


-- Проверка полномочий пользователя, выдающего наказание.
CREATE OR REPLACE FUNCTION enforce_penalty_issuer_role()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF NOT player_has_moderation_role(NEW.issued_by_id) THEN
        RAISE EXCEPTION
            'Only moderators and administrators can issue penalties';
    END IF;

    RETURN NEW;
END;
$$;


CREATE TRIGGER trg_penalty_issuer_role
BEFORE INSERT OR UPDATE OF issued_by_id
ON penalty
FOR EACH ROW
EXECUTE FUNCTION enforce_penalty_issuer_role();


-- Проверка состава матча.
CREATE OR REPLACE FUNCTION check_match_composition(p_match_id BIGINT)
RETURNS VOID
LANGUAGE plpgsql
AS $$
DECLARE
    v_status VARCHAR(12);
    v_match_type VARCHAR(10);

    v_side_count INTEGER;
    v_team_count INTEGER;
    v_distinct_team_count INTEGER;

    v_participant_count INTEGER;
    v_side_1_count INTEGER;
    v_side_2_count INTEGER;

    v_tournament_link_count INTEGER;
BEGIN
    SELECT status, match_type
    INTO v_status, v_match_type
    FROM "match"
    WHERE match_id = p_match_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RETURN;
    END IF;

    -- Проверяем состав при начале или завершении матча.
    IF v_status NOT IN ('IN_PROGRESS', 'COMPLETED') THEN
        RETURN;
    END IF;

    SELECT
        COUNT(*)::INTEGER,
        COUNT(team_id)::INTEGER,
        COUNT(DISTINCT team_id)::INTEGER
    INTO
        v_side_count,
        v_team_count,
        v_distinct_team_count
    FROM match_team
    WHERE match_id = p_match_id;

    IF v_side_count <> 2 THEN
        RAISE EXCEPTION
            'Match % must have exactly two sides',
            p_match_id;
    END IF;

    SELECT
        COUNT(*)::INTEGER,
        (COUNT(*) FILTER (WHERE side_number = 1))::INTEGER,
        (COUNT(*) FILTER (WHERE side_number = 2))::INTEGER
    INTO
        v_participant_count,
        v_side_1_count,
        v_side_2_count
    FROM match_participant
    WHERE match_id = p_match_id;

    IF v_participant_count <> 10
       OR v_side_1_count <> 5
       OR v_side_2_count <> 5
    THEN
        RAISE EXCEPTION
            'Match % must have 10 participants: 5 per side',
            p_match_id;
    END IF;

    SELECT COUNT(*)::INTEGER
    INTO v_tournament_link_count
    FROM tournament_match
    WHERE match_id = p_match_id;

    IF v_match_type = 'RANKED' THEN

        IF v_team_count <> 0 OR v_tournament_link_count <> 0 THEN
            RAISE EXCEPTION
                'Ranked match % cannot have permanent teams or tournament link',
                p_match_id;
        END IF;

    ELSIF v_match_type = 'TOURNAMENT' THEN

        IF v_team_count <> 2 OR v_distinct_team_count <> 2 THEN
            RAISE EXCEPTION
                'Tournament match % must have two different teams',
                p_match_id;
        END IF;

        IF v_tournament_link_count <> 1 THEN
            RAISE EXCEPTION
                'Tournament match % must be linked to TournamentMatch',
                p_match_id;
        END IF;

    ELSE
        RAISE EXCEPTION
            'Unknown match type: %',
            v_match_type;
    END IF;
END;
$$;


-- Отложенная проверка состава после всех операций транзакции.
CREATE OR REPLACE FUNCTION validate_match_composition_trigger()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_match_id BIGINT;
BEGIN
    IF TG_OP = 'DELETE' THEN
        v_match_id := OLD.match_id;
    ELSE
        v_match_id := NEW.match_id;
    END IF;

    -- При переносе записи проверяем также прежний матч.
    IF TG_OP = 'UPDATE'
       AND OLD.match_id IS DISTINCT FROM NEW.match_id
    THEN
        PERFORM check_match_composition(OLD.match_id);
    END IF;

    PERFORM check_match_composition(v_match_id);

    RETURN NULL;
END;
$$;


CREATE CONSTRAINT TRIGGER trg_match_composition_match
AFTER INSERT OR UPDATE OR DELETE
ON "match"
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW
EXECUTE FUNCTION validate_match_composition_trigger();


CREATE CONSTRAINT TRIGGER trg_match_composition_team
AFTER INSERT OR UPDATE OR DELETE
ON match_team
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW
EXECUTE FUNCTION validate_match_composition_trigger();


CREATE CONSTRAINT TRIGGER trg_match_composition_participant
AFTER INSERT OR UPDATE OR DELETE
ON match_participant
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW
EXECUTE FUNCTION validate_match_composition_trigger();
"""


REVERSE_SQL = """
DROP TRIGGER IF EXISTS trg_match_composition_participant
ON match_participant;

DROP TRIGGER IF EXISTS trg_match_composition_team
ON match_team;

DROP TRIGGER IF EXISTS trg_match_composition_match
ON "match";

DROP TRIGGER IF EXISTS trg_penalty_issuer_role
ON penalty;

DROP TRIGGER IF EXISTS trg_match_confirmation_role
ON "match";

DROP FUNCTION IF EXISTS validate_match_composition_trigger();

DROP FUNCTION IF EXISTS check_match_composition(BIGINT);

DROP FUNCTION IF EXISTS enforce_penalty_issuer_role();

DROP FUNCTION IF EXISTS enforce_match_confirmation_role();

DROP FUNCTION IF EXISTS player_has_moderation_role(BIGINT);
"""


class Migration(migrations.Migration):

    dependencies = [
        ('game', '0008_match_ix_match_season_status_date_and_more'),
    ]

    operations = [
        migrations.RunSQL(
            sql=FORWARD_SQL,
            reverse_sql=REVERSE_SQL
        )
    ]