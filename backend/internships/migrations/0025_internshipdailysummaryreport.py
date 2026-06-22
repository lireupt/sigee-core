from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("internships", "0024_internshipdailylogreminder"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="InternshipDailySummaryReport",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("status", models.CharField(choices=[("draft", "Draft"), ("submitted", "Submitted"), ("needs_changes", "Needs Changes"), ("approved", "Approved")], default="draft", max_length=20)),
                ("submitted_at", models.DateTimeField(blank=True, null=True)),
                ("reviewed_at", models.DateTimeField(blank=True, null=True)),
                ("review_feedback", models.TextField(blank=True)),
                ("generated_pdf", models.FileField(blank=True, null=True, upload_to="internship_daily_logs/final_reports/")),
                ("generated_pdf_at", models.DateTimeField(blank=True, null=True)),
                ("source_entry_count", models.PositiveIntegerField(default=0)),
                ("source_approved_hours", models.PositiveIntegerField(default=0)),
                ("snapshot_metadata", models.JSONField(blank=True, default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("assignment", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="daily_summary_report", to="internships.internshipassignment")),
                ("reviewed_by", models.ForeignKey(blank=True, limit_choices_to={"role__in": ["director", "super_director"]}, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="internship_daily_summary_reports_reviewed", to=settings.AUTH_USER_MODEL)),
                ("submitted_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="internship_daily_summary_reports_submitted", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "ordering": ["-updated_at", "-id"],
            },
        ),
        migrations.AddIndex(
            model_name="internshipdailysummaryreport",
            index=models.Index(fields=["status"], name="internships_status_df26f8_idx"),
        ),
        migrations.AddIndex(
            model_name="internshipdailysummaryreport",
            index=models.Index(fields=["submitted_at"], name="internships_submitt_152b4f_idx"),
        ),
        migrations.AddIndex(
            model_name="internshipdailysummaryreport",
            index=models.Index(fields=["reviewed_at"], name="internships_reviewe_419d2a_idx"),
        ),
    ]
