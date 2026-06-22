# Generated manually to repair databases where 0039 was applied before the
# operational-state field/index was added to that migration.

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("internships", "0039_assignment_operational_responsibility_history"),
    ]

    operations = [
        migrations.RunSQL(
            sql=[
                (
                    "ALTER TABLE internships_internshipassignment "
                    "ADD COLUMN IF NOT EXISTS assignment_operational_state "
                    "varchar(32) NOT NULL DEFAULT 'institutional_company'"
                ),
                (
                    "CREATE INDEX IF NOT EXISTS internships_assignm_32b8e9_idx "
                    "ON internships_internshipassignment "
                    "(assignment_operational_state, status)"
                ),
            ],
            reverse_sql=(
                "DROP INDEX IF EXISTS internships_assignm_32b8e9_idx"
            ),
        ),
    ]
