from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("internships", "0006_internship_suggested_fields"),
        ("internships", "0006_rename_internships_status_idx_internships_status_f7773d_idx_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="internship",
            name="suggested_daily_minutes",
            field=models.PositiveIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="internship",
            name="schedule_notes",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="internship",
            name="required_total_minutes",
            field=models.PositiveIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="internship",
            name="planned_start_date",
            field=models.DateField(blank=True, null=True),
        ),
    ]
