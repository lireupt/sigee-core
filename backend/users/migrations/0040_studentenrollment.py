from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone


class Migration(migrations.Migration):
    dependencies = [
        ("users", "0039_schoolyear_and_technician_scope"),
    ]

    operations = [
        migrations.CreateModel(
            name="StudentEnrollment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("required_total_minutes", models.PositiveIntegerField(default=0)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("enrolled", "Enrolled"),
                            ("suspended", "Suspended"),
                            ("completed", "Completed"),
                            ("dropped_out", "Dropped Out"),
                            ("transferred_out", "Transferred Out"),
                        ],
                        default="enrolled",
                        max_length=20,
                    ),
                ),
                ("enrolled_at", models.DateTimeField(default=django.utils.timezone.now)),
                ("completed_at", models.DateTimeField(blank=True, null=True)),
                ("dropped_out_at", models.DateTimeField(blank=True, null=True)),
                ("dropout_reason", models.TextField(blank=True, null=True)),
                ("changed_course_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "changed_course_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="enrollment_course_changes",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "course",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="enrollments",
                        to="users.course",
                    ),
                ),
                (
                    "previous_course",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="enrollments_previous",
                        to="users.course",
                    ),
                ),
                (
                    "school_year",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="enrollments",
                        to="users.schoolyear",
                    ),
                ),
                (
                    "student_profile",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="enrollments",
                        to="users.studentprofile",
                    ),
                ),
            ],
            options={
                "indexes": [
                    models.Index(fields=["school_year", "status"], name="users_enrol_school__4b213f_idx"),
                    models.Index(fields=["course", "school_year"], name="users_enrol_course__28e5a0_idx"),
                ],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("student_profile", "school_year"),
                        name="uniq_student_enrollment_year",
                    )
                ],
            },
        ),
    ]
