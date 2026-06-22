import uuid

from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("internships", "0043_daily_log_exceptions_compensation_sources"),
    ]

    operations = [
        migrations.CreateModel(
            name="InternshipFollowUpRecord",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("contact_date", models.DateTimeField()),
                (
                    "contact_type",
                    models.CharField(
                        choices=[
                            ("in_person", "In person"),
                            ("phone", "Phone"),
                            ("online_meeting", "Online meeting"),
                            ("email", "Email"),
                            ("other", "Other"),
                        ],
                        max_length=32,
                    ),
                ),
                (
                    "participants",
                    models.CharField(
                        choices=[
                            ("student", "Student"),
                            ("tutor", "Tutor"),
                            ("company", "Company"),
                            ("student_and_tutor", "Student and tutor"),
                            ("student_and_company", "Student and company"),
                            ("tutor_and_company", "Tutor and company"),
                            ("all", "All"),
                            ("other", "Other"),
                        ],
                        max_length=32,
                    ),
                ),
                ("participant_notes", models.TextField(blank=True)),
                ("summary", models.TextField()),
                ("internal_notes", models.TextField(blank=True)),
                ("next_steps", models.TextField(blank=True)),
                ("requires_follow_up", models.BooleanField(default=False)),
                ("follow_up_due_date", models.DateField(blank=True, null=True)),
                (
                    "visibility",
                    models.CharField(
                        choices=[
                            ("internal_school", "Internal school"),
                            ("shared_student", "Shared with student"),
                            ("shared_company", "Shared with company/tutor"),
                            ("shared_all", "Shared with all"),
                        ],
                        default="internal_school",
                        max_length=32,
                    ),
                ),
                ("archived_at", models.DateTimeField(blank=True, null=True)),
                ("archive_reason", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "assignment",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="follow_up_records",
                        to="internships.internshipassignment",
                    ),
                ),
                (
                    "archived_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="internship_follow_up_records_archived",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "created_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="internship_follow_up_records_created",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": ["-contact_date", "-created_at", "-id"],
            },
        ),
        migrations.AddIndex(
            model_name="internshipfollowuprecord",
            index=models.Index(fields=["assignment", "contact_date"], name="internships_assignm_6efeed_idx"),
        ),
        migrations.AddIndex(
            model_name="internshipfollowuprecord",
            index=models.Index(fields=["assignment", "visibility"], name="internships_assignm_a77c10_idx"),
        ),
        migrations.AddIndex(
            model_name="internshipfollowuprecord",
            index=models.Index(fields=["assignment", "archived_at"], name="internships_fup_arch_idx"),
        ),
        migrations.AddIndex(
            model_name="internshipfollowuprecord",
            index=models.Index(fields=["requires_follow_up", "follow_up_due_date"], name="internships_require_87d36e_idx"),
        ),
    ]
