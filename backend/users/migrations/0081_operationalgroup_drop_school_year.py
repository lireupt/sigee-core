from django.db import migrations, models


def deactivate_duplicate_groups_per_course(apps, schema_editor):
    """Keep one active OperationalGroup per Course; deactivate older duplicates.

    Older = lower ``school_year__starts_on``, then lower ``id``. Most recent
    active group per course wins. Newly inactive duplicates are flagged via
    ``description`` so operators can audit the change.
    """
    OperationalGroup = apps.get_model("users", "OperationalGroup")
    OperationalGroupCourse = apps.get_model("users", "OperationalGroupCourse")

    course_groups = {}
    qs = (
        OperationalGroupCourse.objects
        .select_related("group", "group__school_year", "course")
        .order_by("course_id", "-group__school_year__starts_on", "-group_id")
    )
    for link in qs.iterator():
        if not link.group.is_active:
            continue
        course_groups.setdefault(link.course_id, []).append(link.group)

    legacy_marker = "[legacy] Desativada automaticamente: a coordenação passou a ser permanente por curso."
    for course_id, groups in course_groups.items():
        if len(groups) <= 1:
            continue
        winner = groups[0]
        for loser in groups[1:]:
            if loser.id == winner.id:
                continue
            description = loser.description or ""
            if legacy_marker not in description:
                description = (description + "\n\n" + legacy_marker).strip()
            OperationalGroup.objects.filter(pk=loser.pk).update(
                is_active=False,
                description=description,
            )


def noop(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0080_operational_assignment_end_reason"),
    ]

    operations = [
        migrations.RunPython(deactivate_duplicate_groups_per_course, noop),
        migrations.AlterModelOptions(
            name="operationalgroup",
            options={"ordering": ["name"]},
        ),
        migrations.RemoveIndex(
            model_name="operationalgroup",
            name="users_opera_school__7af672_idx",
        ),
        migrations.RemoveIndex(
            model_name="operationalgroup",
            name="users_opera_copied__15fb8a_idx",
        ),
        migrations.RemoveField(
            model_name="operationalgroup",
            name="copied_from_group",
        ),
        migrations.RemoveField(
            model_name="operationalgroup",
            name="school_year",
        ),
    ]
