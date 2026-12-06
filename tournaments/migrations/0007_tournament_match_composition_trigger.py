from django.db import migrations


FORWARD_SQL = """
-- Повторная проверка состава матча при изменении
-- или удалении связи с турнирной сеткой.
CREATE CONSTRAINT TRIGGER trg_tournament_match_composition
AFTER INSERT OR UPDATE OR DELETE
ON tournament_match
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW
EXECUTE FUNCTION validate_match_composition_trigger();
"""


REVERSE_SQL = """
DROP TRIGGER IF EXISTS trg_tournament_match_composition
ON tournament_match;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('tournaments', '0006_tournament_integrity_triggers'),
    ]

    operations = [
        migrations.RunSQL(
            sql=FORWARD_SQL,
            reverse_sql=REVERSE_SQL
        )
    ]