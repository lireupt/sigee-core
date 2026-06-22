from decimal import Decimal

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("internships", "0022_internshipscheduleday"),
    ]

    operations = [
        migrations.CreateModel(
            name="InternshipExpectedLogDay",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("expected_date", models.DateField()),
                ("expected_hours", models.DecimalField(decimal_places=2, max_digits=5)),
                ("source_weekday", models.CharField(choices=[("mon", "Mon"), ("tue", "Tue"), ("wed", "Wed"), ("thu", "Thu"), ("fri", "Fri"), ("sat", "Sat"), ("sun", "Sun")], max_length=3)),
                ("status", models.CharField(choices=[("pending", "Pending"), ("submitted", "Submitted"), ("approved", "Approved"), ("missing", "Missing"), ("excused", "Excused"), ("not_required", "Not Required")], default="pending", max_length=20)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("assignment", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="expected_log_days", to="internships.internshipassignment")),
                ("daily_log", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="expected_days", to="internships.internshipdailylog")),
                ("entry", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="expected_days", to="internships.internshipdailylogentry")),
            ],
            options={
                "ordering": ["expected_date", "id"],
            },
        ),
        migrations.AddConstraint(
            model_name="internshipexpectedlogday",
            constraint=models.UniqueConstraint(fields=("assignment", "expected_date"), name="uniq_expected_log_day_assignment_date"),
        ),
        migrations.AddConstraint(
            model_name="internshipexpectedlogday",
            constraint=models.CheckConstraint(condition=models.Q(expected_hours__gt=0), name="expected_log_day_hours_gt_zero"),
        ),
        migrations.AddConstraint(
            model_name="internshipexpectedlogday",
            constraint=models.CheckConstraint(
                condition=models.Q(source_weekday__in=["mon", "tue", "wed", "thu", "fri", "sat", "sun"]),
                name="expected_log_day_source_weekday_valid",
            ),
        ),
        migrations.AddIndex(
            model_name="internshipexpectedlogday",
            index=models.Index(fields=["assignment", "expected_date"], name="internships_assignm_f66073_idx"),
        ),
        migrations.AddIndex(
            model_name="internshipexpectedlogday",
            index=models.Index(fields=["status"], name="internships_status_53b3d6_idx"),
        ),
    ]
