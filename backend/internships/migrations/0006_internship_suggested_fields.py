from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("internships", "0005_internship_schedule_and_timesheets"),
    ]

    operations = [
        migrations.AddField(
            model_name="internship",
            name="suggested_start_date",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="internship",
            name="suggested_end_date",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="internship",
            name="suggested_weekdays",
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AddField(
            model_name="internship",
            name="suggested_time_start",
            field=models.TimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="internship",
            name="suggested_time_end",
            field=models.TimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="internship",
            name="suggested_break_minutes",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="internship",
            name="suggested_total_minutes",
            field=models.PositiveIntegerField(blank=True, null=True),
        ),
    ]
