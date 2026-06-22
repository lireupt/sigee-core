from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("internships", "0007_suggested_daily_minutes_and_notes"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunSQL(
                    sql=(
                        "ALTER TABLE internships_internship "
                        "ADD COLUMN IF NOT EXISTS required_total_minutes integer;"
                    ),
                    reverse_sql="ALTER TABLE internships_internship DROP COLUMN IF EXISTS required_total_minutes;",
                ),
                migrations.RunSQL(
                    sql=(
                        "ALTER TABLE internships_internship "
                        "ADD COLUMN IF NOT EXISTS planned_start_date date;"
                    ),
                    reverse_sql="ALTER TABLE internships_internship DROP COLUMN IF EXISTS planned_start_date;",
                ),
            ],
            state_operations=[],
        ),
    ]
