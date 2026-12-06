from django.db import migrations


FORWARD_SQL = """
-- Создатель турнира должен быть модератором или администратором.
CREATE OR REPLACE FUNCTION enforce_tournament_creator_role()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF NOT player_has_moderation_role(NEW.created_by_id) THEN
        RAISE EXCEPTION
            'Only moderators and administrators can create tournaments';
    END IF;

    RETURN NEW;
END;
$$;


CREATE TRIGGER trg_tournament_creator_role
BEFORE INSERT OR UPDATE OF created_by_id
ON tournament
FOR EACH ROW
EXECUTE FUNCTION enforce_tournament_creator_role();


-- Проверка состава команды и снимка участников регистрации.
CREATE OR REPLACE FUNCTION check_registration_snapshot(
    p_registration_id BIGINT
)
RETURNS VOID
LANGUAGE plpgsql
AS $$
DECLARE
    v_team_id BIGINT;
    v_registration_status VARCHAR(15);
    v_registered_at TIMESTAMPTZ;

    v_tournament_status VARCHAR(20);
    v_registration_starts_at TIMESTAMPTZ;
    v_registration_ends_at TIMESTAMPTZ;

    v_team_status VARCHAR(10);
    v_active_count INTEGER;
    v_snapshot_count INTEGER;
BEGIN
    SELECT
        tr.team_id,
        tr.status,
        tr.registered_at,
        t.status,
        t.registration_starts_at,
        t.registration_ends_at
    INTO
        v_team_id,
        v_registration_status,
        v_registered_at,
        v_tournament_status,
        v_registration_starts_at,
        v_registration_ends_at
    FROM tournament_registration tr
    JOIN tournament t
        ON t.tournament_id = tr.tournament_id
    WHERE tr.registration_id = p_registration_id;

    IF NOT FOUND THEN
        RETURN;
    END IF;

    IF v_registration_status <> 'REGISTERED' THEN
        RETURN;
    END IF;

    -- Блокируем команду, чтобы её состав не изменился
    -- одновременно с регистрацией.
    SELECT status
    INTO v_team_status
    FROM team
    WHERE team_id = v_team_id
    FOR UPDATE;

    IF v_team_status <> 'ACTIVE' THEN
        RAISE EXCEPTION
            'Only active teams can participate in tournaments';
    END IF;

    IF v_tournament_status <> 'REGISTRATION_OPEN' THEN
        RAISE EXCEPTION
            'Tournament registration is not open';
    END IF;

    IF v_registered_at < v_registration_starts_at
       OR v_registered_at > v_registration_ends_at
    THEN
        RAISE EXCEPTION
            'Registration is outside the allowed time interval';
    END IF;

    SELECT COUNT(*)::INTEGER
    INTO v_active_count
    FROM team_membership
    WHERE team_id = v_team_id
      AND left_at IS NULL;

    IF v_active_count <> 5 THEN
        RAISE EXCEPTION
            'Team must have exactly five active members';
    END IF;

    SELECT COUNT(*)::INTEGER
    INTO v_snapshot_count
    FROM tournament_registration_participant
    WHERE registration_id = p_registration_id;

    IF v_snapshot_count <> 5 THEN
        RAISE EXCEPTION
            'Registration must contain exactly five participants';
    END IF;

    -- Проверяем, что состав снимка полностью совпадает
    -- с действующим составом команды.
    IF EXISTS (
        SELECT player_id, member_role
        FROM team_membership
        WHERE team_id = v_team_id
          AND left_at IS NULL

        EXCEPT

        SELECT player_id, member_role
        FROM tournament_registration_participant
        WHERE registration_id = p_registration_id
    )
    OR EXISTS (
        SELECT player_id, member_role
        FROM tournament_registration_participant
        WHERE registration_id = p_registration_id

        EXCEPT

        SELECT player_id, member_role
        FROM team_membership
        WHERE team_id = v_team_id
          AND left_at IS NULL
    )
    THEN
        RAISE EXCEPTION
            'Registration roster does not match the active team roster';
    END IF;
END;
$$;


-- Отложенная проверка после формирования всей регистрации.
CREATE OR REPLACE FUNCTION validate_registration_snapshot_trigger()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_registration_id BIGINT;
BEGIN
    IF TG_TABLE_NAME = 'tournament_registration' THEN

        IF TG_OP = 'DELETE' THEN
            RETURN NULL;
        END IF;

        v_registration_id := NEW.registration_id;

    ELSE

        IF TG_OP = 'DELETE' THEN
            v_registration_id := OLD.registration_id;
        ELSE
            v_registration_id := NEW.registration_id;
        END IF;

        IF TG_OP = 'UPDATE'
           AND OLD.registration_id IS DISTINCT FROM NEW.registration_id
        THEN
            PERFORM check_registration_snapshot(OLD.registration_id);
        END IF;

    END IF;

    PERFORM check_registration_snapshot(v_registration_id);

    RETURN NULL;
END;
$$;


CREATE CONSTRAINT TRIGGER trg_registration_snapshot
AFTER INSERT OR UPDATE OR DELETE
ON tournament_registration
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW
EXECUTE FUNCTION validate_registration_snapshot_trigger();


CREATE CONSTRAINT TRIGGER trg_registration_participants_snapshot
AFTER INSERT OR UPDATE OR DELETE
ON tournament_registration_participant
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW
EXECUTE FUNCTION validate_registration_snapshot_trigger();


-- Турнирный матч должен ссылаться только на матч типа TOURNAMENT.
CREATE OR REPLACE FUNCTION enforce_tournament_match_link()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_match_type VARCHAR(10);
BEGIN
    IF TG_TABLE_NAME = 'tournament_match' THEN

        IF NEW.match_id IS NULL THEN
            RETURN NEW;
        END IF;

        SELECT match_type
        INTO v_match_type
        FROM "match"
        WHERE match_id = NEW.match_id;

        IF v_match_type IS DISTINCT FROM 'TOURNAMENT' THEN
            RAISE EXCEPTION
                'TournamentMatch must reference a TOURNAMENT match';
        END IF;

    ELSE

        IF NEW.match_type <> 'TOURNAMENT'
           AND EXISTS (
               SELECT 1
               FROM tournament_match
               WHERE match_id = NEW.match_id
           )
        THEN
            RAISE EXCEPTION
                'A linked tournament match cannot become a ranked match';
        END IF;

    END IF;

    RETURN NEW;
END;
$$;


CREATE TRIGGER trg_tournament_match_link
AFTER INSERT OR UPDATE OF match_id
ON tournament_match
FOR EACH ROW
EXECUTE FUNCTION enforce_tournament_match_link();


CREATE TRIGGER trg_match_tournament_type
AFTER UPDATE OF match_type
ON "match"
FOR EACH ROW
EXECUTE FUNCTION enforce_tournament_match_link();


-- Маршруты должны соединять матчи одного турнира
-- и не образовывать циклов.
CREATE OR REPLACE FUNCTION enforce_tournament_route_rules()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_source_tournament_id BIGINT;
    v_target_tournament_id BIGINT;

    v_old_source_id BIGINT := NULL;
    v_old_outcome VARCHAR(6) := NULL;

    v_cycle_exists BOOLEAN;
BEGIN
    SELECT tournament_id
    INTO v_source_tournament_id
    FROM tournament_match
    WHERE tournament_match_id = NEW.source_tournament_match_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Source tournament match does not exist';
    END IF;

    SELECT tournament_id
    INTO v_target_tournament_id
    FROM tournament_match
    WHERE tournament_match_id = NEW.target_tournament_match_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Target tournament match does not exist';
    END IF;

    IF v_source_tournament_id <> v_target_tournament_id THEN
        RAISE EXCEPTION
            'Route source and target must belong to the same tournament';
    END IF;

    -- Сериализуем изменения сетки одного турнира.
    PERFORM 1
    FROM tournament
    WHERE tournament_id = v_source_tournament_id
    FOR UPDATE;

    IF TG_OP = 'UPDATE' THEN
        v_old_source_id := OLD.source_tournament_match_id;
        v_old_outcome := OLD.outcome;
    END IF;

    -- Проверяем, существует ли уже путь от цели к источнику.
    -- Если существует, добавление нового маршрута создаст цикл.
    WITH RECURSIVE reachable(match_id) AS (
        SELECT NEW.target_tournament_match_id

        UNION

        SELECT route.target_tournament_match_id
        FROM tournament_match_route route
        JOIN reachable
          ON route.source_tournament_match_id = reachable.match_id
        WHERE
            route.source_tournament_match_id
                IS DISTINCT FROM v_old_source_id
            OR route.outcome IS DISTINCT FROM v_old_outcome
    )
    SELECT EXISTS (
        SELECT 1
        FROM reachable
        WHERE match_id = NEW.source_tournament_match_id
    )
    INTO v_cycle_exists;

    IF v_cycle_exists THEN
        RAISE EXCEPTION
            'Tournament bracket cannot contain cycles';
    END IF;

    RETURN NEW;
END;
$$;


CREATE TRIGGER trg_tournament_route_rules
BEFORE INSERT OR UPDATE
ON tournament_match_route
FOR EACH ROW
EXECUTE FUNCTION enforce_tournament_route_rules();
"""

REVERSE_SQL = """
DROP TRIGGER IF EXISTS trg_tournament_route_rules
ON tournament_match_route;

DROP TRIGGER IF EXISTS trg_match_tournament_type
ON "match";

DROP TRIGGER IF EXISTS trg_tournament_match_link
ON tournament_match;

DROP TRIGGER IF EXISTS trg_registration_participants_snapshot
ON tournament_registration_participant;

DROP TRIGGER IF EXISTS trg_registration_snapshot
ON tournament_registration;

DROP TRIGGER IF EXISTS trg_tournament_creator_role
ON tournament;

DROP FUNCTION IF EXISTS enforce_tournament_route_rules();

DROP FUNCTION IF EXISTS enforce_tournament_match_link();

DROP FUNCTION IF EXISTS validate_registration_snapshot_trigger();

DROP FUNCTION IF EXISTS check_registration_snapshot(BIGINT);

DROP FUNCTION IF EXISTS enforce_tournament_creator_role();
"""


class Migration(migrations.Migration):

    dependencies = [
        ('game', '0009_match_integrity_triggers'),
        ('teams', '0004_team_integrity_triggers'),
        ('tournaments', '0005_tournamentregistration_ix_reg_tournament_status'),
    ]

    operations = [
        migrations.RunSQL(
            sql=FORWARD_SQL,
            reverse_sql=REVERSE_SQL
        )
    ]