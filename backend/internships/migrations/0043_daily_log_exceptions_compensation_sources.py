from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("internships", "0042_final_planning_governance"),
    ]

    operations = [
        migrations.AddField(
            model_name="internshipexpectedlogday",
            name="source_type",
            field=models.CharField(
                choices=[
                    ("planned", "Planned"),
                    ("compensation", "Compensation"),
                    ("extraordinary", "Extraordinary"),
                ],
                default="planned",
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name="internshipdailylogentry",
            name="expected_day",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="daily_log_entries",
                to="internships.internshipexpectedlogday",
            ),
        ),
        migrations.AddField(
            model_name="internshipdailylogentry",
            name="source_type",
            field=models.CharField(
                choices=[
                    ("planned", "Planned"),
                    ("compensation", "Compensation"),
                    ("extraordinary", "Extraordinary"),
                ],
                default="planned",
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name="internshipdailylogentry",
            name="extraordinary_reason",
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.AddField(
            model_name="internshipexpecteddayexception",
            name="requires_compensation",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="internshipexpecteddayexception",
            name="compensation_date",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="internshipexpecteddayexception",
            name="compensation_expected_day",
            field=models.OneToOneField(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="compensation_source_exception",
                to="internships.internshipexpectedlogday",
            ),
        ),
        migrations.AddIndex(
            model_name="internshipexpectedlogday",
            index=models.Index(fields=["assignment", "source_type"], name="expday_assign_source_idx"),
        ),
        migrations.AddIndex(
            model_name="internshipdailylogentry",
            index=models.Index(fields=["assignment", "source_type"], name="dlogentry_assign_source_idx"),
        ),
    ]
