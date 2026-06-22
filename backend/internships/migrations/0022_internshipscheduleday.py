from decimal import Decimal

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("internships", "0021_backfill_internship_daily_logs"),
    ]

    operations = [
        migrations.CreateModel(
            name="InternshipScheduleDay",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("phase", models.CharField(choices=[("suggested", "Suggested"), ("final", "Final")], max_length=20)),
                ("weekday", models.CharField(choices=[("mon", "Mon"), ("tue", "Tue"), ("wed", "Wed"), ("thu", "Thu"), ("fri", "Fri"), ("sat", "Sat"), ("sun", "Sun")], max_length=3)),
                ("expected_hours", models.DecimalField(decimal_places=2, default=Decimal("0"), max_digits=5)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "internship",
                    models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="schedule_days", to="internships.internship"),
                ),
            ],
            options={
                "ordering": ["internship_id", "phase", "weekday"],
            },
        ),
        migrations.AddConstraint(
            model_name="internshipscheduleday",
            constraint=models.UniqueConstraint(fields=("internship", "phase", "weekday"), name="uniq_internship_schedule_day_phase_weekday"),
        ),
        migrations.AddConstraint(
            model_name="internshipscheduleday",
            constraint=models.CheckConstraint(
                condition=models.Q(is_active=False) | models.Q(expected_hours__gt=0),
                name="internship_schedule_day_active_hours_gt_zero",
            ),
        ),
        migrations.AddConstraint(
            model_name="internshipscheduleday",
            constraint=models.CheckConstraint(
                condition=models.Q(weekday__in=["mon", "tue", "wed", "thu", "fri", "sat", "sun"]),
                name="internship_schedule_day_weekday_valid",
            ),
        ),
        migrations.AddIndex(
            model_name="internshipscheduleday",
            index=models.Index(fields=["internship", "phase", "is_active"], name="internships_interns_3ea461_idx"),
        ),
        migrations.AddIndex(
            model_name="internshipscheduleday",
            index=models.Index(fields=["phase", "weekday"], name="internships_phase_b0ec9d_idx"),
        ),
    ]
