# Phase 1 of the Turma split (audit "Turma identity vs annual ClassGroup").
#
# Promotes ``ClassGroup.turma`` to NOT NULL after the backfill in 0083, swaps
# the unique constraint from
#   (school_year, course, curricular_year, code)
# to
#   (school_year, turma)
# so the same permanent Turma cannot have two annual placements in the same
# SchoolYear, and verifies the backfill left no orphan rows.

import django.db.models.deletion
from django.db import migrations, models


def assert_no_orphan_class_groups(apps, schema_editor):
    ClassGroup = apps.get_model("users", "ClassGroup")
    orphan_count = ClassGroup.objects.filter(turma__isnull=True).count()
    if orphan_count:
        raise RuntimeError(
            f"Cannot promote ClassGroup.turma to NOT NULL: {orphan_count} ClassGroup row(s) "
            "still have turma IS NULL. Re-run migration 0083 backfill or fix the data."
        )


def noop(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0083_turma"),
    ]

    operations = [
        migrations.RunPython(assert_no_orphan_class_groups, noop),
        migrations.RemoveConstraint(
            model_name="classgroup",
            name="uniq_class_group_year_course_curricular_code",
        ),
        migrations.AlterField(
            model_name="classgroup",
            name="turma",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="occurrences",
                to="users.turma",
            ),
        ),
        migrations.AddConstraint(
            model_name="classgroup",
            constraint=models.UniqueConstraint(
                fields=("school_year", "turma"),
                name="uniq_class_group_year_turma",
            ),
        ),
    ]
