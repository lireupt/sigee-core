from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone


class Migration(migrations.Migration):

    dependencies = [
        ("internships", "0023_internshipexpectedlogday"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="InternshipDailyLogReminder",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("reminder_type", models.CharField(choices=[("missing_single", "Missing Single"), ("missing_multiple", "Missing Multiple")], max_length=20)),
                ("missing_dates_snapshot", models.JSONField(default=list)),
                ("missing_count", models.PositiveIntegerField()),
                ("sent_at", models.DateTimeField(db_index=True, default=django.utils.timezone.now)),
                ("channel", models.CharField(choices=[("in_app", "In-App")], default="in_app", max_length=20)),
                ("status", models.CharField(choices=[("sent", "Sent"), ("superseded", "Superseded")], default="sent", max_length=20)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("assignment", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="daily_log_reminders", to="internships.internshipassignment")),
                ("student", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="internship_daily_log_reminders", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "ordering": ["-sent_at", "-id"],
            },
        ),
        migrations.AddIndex(
            model_name="internshipdailylogreminder",
            index=models.Index(fields=["assignment", "sent_at"], name="internships_assignm_46beb5_idx"),
        ),
        migrations.AddIndex(
            model_name="internshipdailylogreminder",
            index=models.Index(fields=["student", "sent_at"], name="internships_student_74bfc3_idx"),
        ),
        migrations.AddIndex(
            model_name="internshipdailylogreminder",
            index=models.Index(fields=["reminder_type", "status", "sent_at"], name="internships_reminde_7a5e38_idx"),
        ),
    ]
