from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone


def backfill_final_planning_lock(apps, schema_editor):
    Internship = apps.get_model("internships", "Internship")
    planned = Internship.objects.filter(
        models.Q(finalized_at__isnull=False)
        | models.Q(final_start_date__isnull=False)
        | models.Q(final_end_date__isnull=False)
        | models.Q(final_time_start__isnull=False)
        | models.Q(final_time_end__isnull=False)
        | models.Q(final_total_minutes__isnull=False)
    )
    for internship in planned.iterator():
        update_values = {"final_planning_locked": True}
        if internship.finalized_at:
            update_values["final_planning_approved_at"] = internship.finalized_at
            update_values["final_planning_approved_by_id"] = internship.finalized_by_id
        Internship.objects.filter(pk=internship.pk).update(**update_values)


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("internships", "0041_internship_school_created_source"),
    ]

    operations = [
        migrations.AddField(
            model_name="internship",
            name="final_planning_approved_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="internship",
            name="final_planning_approved_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="internships_final_planning_approved",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="internship",
            name="final_planning_last_changed_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="internship",
            name="final_planning_last_changed_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="internships_final_planning_changed",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="internship",
            name="final_planning_locked",
            field=models.BooleanField(default=False),
        ),
        migrations.CreateModel(
            name="FinalPlanningRevision",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("changed_at", models.DateTimeField(default=django.utils.timezone.now)),
                ("reason", models.TextField()),
                ("previous_values", models.JSONField(default=dict)),
                ("new_values", models.JSONField(default=dict)),
                ("revision_number", models.PositiveIntegerField()),
                (
                    "changed_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="final_planning_revisions",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "internship",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="final_planning_revisions",
                        to="internships.internship",
                    ),
                ),
            ],
            options={
                "ordering": ["-changed_at", "-id"],
            },
        ),
        migrations.AddIndex(
            model_name="finalplanningrevision",
            index=models.Index(fields=["internship", "-changed_at"], name="fplan_rev_int_chg_idx"),
        ),
        migrations.AddConstraint(
            model_name="finalplanningrevision",
            constraint=models.UniqueConstraint(
                fields=("internship", "revision_number"),
                name="uniq_final_plan_rev_no",
            ),
        ),
        migrations.RunPython(backfill_final_planning_lock, migrations.RunPython.noop),
    ]
