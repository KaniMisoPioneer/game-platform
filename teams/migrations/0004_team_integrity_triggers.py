from django.db import migrations


FORWARD_SQL = """
CREATE OR REPLACE FUNCTION enforce_team_membership_rules()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_status VARCHAR(10);
    v_active_count INTEGER;
BEGIN
    SELECT status
    INTO v_status
    FROM team
    WHERE team_id = NEW.team_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Team % does not exist', NEW.team_id;
    END IF;

    IF NEW.left_at IS NOT NULL THEN
        RETURN NEW;
    END IF;

    IF v_status <> 'ACTIVE' THEN
        RAISE EXCEPTION
            'Cannot add an active member to disbanded team %',
            NEW.team_id;
    END IF;

    SELECT COUNT(*)
    INTO v_active_count
    FROM team_membership
    WHERE team_id = NEW.team_id
      AND left_at IS NULL
      AND membership_id IS DISTINCT FROM NEW.membership_id;

    IF v_active_count >= 5 THEN
        RAISE EXCEPTION
            'Team % already has five active members',
            NEW.team_id;
    END IF;

    RETURN NEW;
END;
$$;


CREATE TRIGGER trg_team_membership_rules
BEFORE INSERT OR UPDATE OF team_id, left_at
ON team_membership
FOR EACH ROW
EXECUTE FUNCTION enforce_team_membership_rules();


CREATE OR REPLACE FUNCTION enforce_team_disband_rules()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF NEW.status = 'DISBANDED'
       AND OLD.status IS DISTINCT FROM NEW.status
       AND EXISTS (
           SELECT 1
           FROM team_membership
           WHERE team_id = NEW.team_id
             AND left_at IS NULL
       )
    THEN
        RAISE EXCEPTION
            'Cannot disband team % while it has active members',
            NEW.team_id;
    END IF;

    RETURN NEW;
END;
$$;


CREATE TRIGGER trg_team_disband_rules
BEFORE UPDATE OF status
ON team
FOR EACH ROW
EXECUTE FUNCTION enforce_team_disband_rules();
"""


REVERSE_SQL = """
DROP TRIGGER IF EXISTS trg_team_membership_rules
ON team_membership;

DROP TRIGGER IF EXISTS trg_team_disband_rules
ON team;

DROP FUNCTION IF EXISTS enforce_team_membership_rules();

DROP FUNCTION IF EXISTS enforce_team_disband_rules();
"""


class Migration(migrations.Migration):

    dependencies = [
        ('teams', '0003_teammembership_ix_team_active_members'),
    ]

    operations = [
        migrations.RunSQL(
            sql=FORWARD_SQL,
            reverse_sql=REVERSE_SQL
        )
    ]