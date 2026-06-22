"""Close legacy DC assignments with ``class_group=NULL`` and forbid them going forward.

Pre-migration semantics: a row in ``OperationalGroupCourseDirectorAssignment``
with ``class_group=NULL`` was ambiguously interpreted as "directs the full
curricular year". That allowed DCs without an explicit ``class_group`` to see
every student of the year, contradicting the SIGEE rule that **each turma has
exactly one DC and a DC is assigned to one or more turmas explicitly by the
Super Director**.

This migration does NOT expand legacy NULL rows into per-class assignments —
that decision belongs to the Super Director (manual assignment). Instead, it:

1. Closes every active ``OperationalGroupCourseDirectorAssignment`` with
   ``class_group=NULL`` by:
   * ``is_active = False``
   * ``status = "ended"``
   * ``end_reason = "legacy_null_class_group_requires_manual_assignment"``
   * ``end_note`` preserves the previous note if any
   * ``ended_at = now()`` (only when not already set)

   The row is kept for history so the audit trail survives.

2. Adds a ``CheckConstraint`` that forbids the combination
   ``is_active=True AND status='active' AND class_group IS NULL`` from being
   inserted again — at the database level, no application-layer bypass.

After running this migration, those DCs surface in
``audit_director_assignments`` under ``directors_needing_class_assignment``
and ``legacy_closed_assignments``. A Super Director then creates the
explicit per-class assignments manually.

The migration is idempotent (re-running it is a no-op once all NULL rows are
closed).
"""

from django.db import migrations, models


END_REASON_LEGACY_NULL = "legacy_null_class_group_requires_manual_assignment"


def close_legacy_null_assignments(apps, schema_editor):
    Assignment = apps.get_model("users", "OperationalGroupCourseDirectorAssignment")
    from django.utils import timezone

    now = timezone.now()
    qs = Assignment.objects.filter(
        class_group__isnull=True,
        is_active=True,
        status="active",
    )
    for assignment in qs.iterator():
        assignment.is_active = False
        assignment.status = "ended"
        assignment.end_reason = END_REASON_LEGACY_NULL[:100]
        if not assignment.end_note:
            assignment.end_note = (
                "Encerrado pela migração 0089: assignment legacy sem turma explícita. "
                "O Super Diretor deve criar atribuições por turma manualmente."
            )
        if assignment.ended_at is None:
            assignment.ended_at = now
        assignment.save(
            update_fields=[
                "is_active",
                "status",
                "end_reason",
                "end_note",
                "ended_at",
                "updated_at",
            ]
        )


def reverse_close_legacy_null(apps, schema_editor):
    # Reversal is intentionally a no-op: re-opening these rows would restore
    # ambiguous scope and would also collide with the CheckConstraint added
    # below if it is still active.
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0088_company_operational_access"),
    ]

    operations = [
        migrations.RunPython(close_legacy_null_assignments, reverse_close_legacy_null),
        migrations.AddConstraint(
            model_name="operationalgroupcoursedirectorassignment",
            constraint=models.CheckConstraint(
                check=(
                    ~models.Q(is_active=True, status="active")
                    | models.Q(class_group__isnull=False)
                ),
                name="no_active_assignment_without_class_group",
            ),
        ),
    ]
