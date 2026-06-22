"""Audit ``OperationalGroupCourseDirectorAssignment`` rows for inconsistencies.

Run with::

    python manage.py audit_director_assignments
    python manage.py audit_director_assignments --json

Reports (each section is a list of structured entries):

- ``legacy_closed_assignments``
    Assignments closed by migration 0089 because they were stuck with
    ``class_group=NULL``. Surfaced so a Super Director can recreate the
    per-class attribution manually.

- ``directors_needing_class_assignment``
    DCs with a coordination-area membership (``has_course_scope=True``) but
    no active per-class assignment. These users see "no_class_scope" in the
    frontend and need a manual class attribution.

- ``directors_without_course_scope``
    DCs whose identity is asserted but who have NO ``OperationalGroupMembership``
    at all — the Super Director has not placed them in any coordination
    area yet.

- ``assignments_with_null_class_group``
    Should always be empty after migration 0089 (the CheckConstraint
    forbids new rows). If anything appears here it is a sign of direct
    SQL writes bypassing the model.

- ``class_groups_without_director``
    ``ClassGroup`` rows in active school years that have NO active DC. The
    Super Director must assign a DC before the class becomes operational.

- ``class_groups_with_multiple_directors``
    Should always be empty (the unique partial index enforces "one DC per
    class"), but reported to catch historical duplicates from before the
    constraint existed.

- ``active_but_terminal_status``
    ``is_active=True`` while ``status`` is ``ended``/``replaced`` — a known
    data-drift pattern. Surfaced for cleanup.
"""

from __future__ import annotations

import json
from collections import defaultdict

from django.core.management.base import BaseCommand
from django.db.models import Count, Exists, OuterRef

from users.models import (
    ClassGroup,
    OperationalGroupCourseDirectorAssignment,
    OperationalGroupMembership,
    SchoolResponsibility,
    SchoolYear,
    User,
)
from users.services.school_responsibilities import (
    get_effective_school_responsibilities,
)


LEGACY_NULL_END_REASON = "legacy_null_class_group_requires_manual_assignment"


class Command(BaseCommand):
    help = "Audit OperationalGroupCourseDirectorAssignment rows for inconsistencies."

    def add_arguments(self, parser):
        parser.add_argument(
            "--json",
            action="store_true",
            help="Emit a machine-readable JSON document instead of text.",
        )

    def handle(self, *args, **options):
        findings = {
            "legacy_closed_assignments": self._legacy_closed_assignments(),
            "directors_needing_class_assignment": self._directors_needing_class_assignment(),
            "directors_without_course_scope": self._directors_without_course_scope(),
            "assignments_with_null_class_group": self._assignments_null_class_group(),
            "class_groups_without_director": self._class_groups_without_director(),
            "class_groups_with_multiple_directors": self._class_groups_with_multiple_directors(),
            "active_but_terminal_status": self._active_but_terminal_status(),
        }

        if options.get("json"):
            self.stdout.write(json.dumps(findings, indent=2, sort_keys=True, default=str))
            return

        for section, rows in findings.items():
            self.stdout.write(self.style.MIGRATE_HEADING(f"\n[{section}] {len(rows)} entries"))
            if not rows:
                self.stdout.write("  (none)")
                continue
            for row in rows:
                self.stdout.write(f"  - {row}")

    # ----- helpers --------------------------------------------------------

    def _dc_identity_users(self):
        """Return User ids that hold the DC responsibility (effective)."""
        # Anyone with role director/course_director plus any explicit
        # SchoolResponsibility row for DIRECTOR.
        role_qs = User.objects.filter(role__in=["director", "course_director"])
        responsibility_qs = User.objects.filter(
            school_responsibilities__responsibility=SchoolResponsibility.RESPONSIBILITY_DIRECTOR,
            school_responsibilities__is_active=True,
        )
        ids = set(role_qs.values_list("id", flat=True))
        ids.update(responsibility_qs.values_list("id", flat=True))
        return ids

    # ----- sections -------------------------------------------------------

    def _legacy_closed_assignments(self):
        qs = (
            OperationalGroupCourseDirectorAssignment.objects.filter(
                end_reason=LEGACY_NULL_END_REASON,
            )
            .select_related("group_course__course", "curricular_year", "director")
            .order_by("group_course__course__name", "director__email")
        )
        return [
            {
                "id": row.id,
                "director_email": row.director.email,
                "course": str(row.group_course.course),
                "curricular_year": row.curricular_year.value,
                "ended_at": row.ended_at,
            }
            for row in qs
        ]

    def _directors_needing_class_assignment(self):
        results = []
        candidate_ids = self._dc_identity_users()
        active_assignment = OperationalGroupCourseDirectorAssignment.objects.filter(
            director_id=OuterRef("pk"),
            is_active=True,
            status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
            class_group__isnull=False,
        )
        users = (
            User.objects.filter(id__in=candidate_ids)
            .annotate(has_active_class=Exists(active_assignment))
            .filter(has_active_class=False)
        )
        for user in users.iterator():
            effective = get_effective_school_responsibilities(user)
            if SchoolResponsibility.RESPONSIBILITY_DIRECTOR not in effective:
                continue
            membership_groups = list(
                OperationalGroupMembership.objects.filter(
                    user=user,
                    role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
                    group__is_active=True,
                ).values_list("group_id", flat=True)
            )
            if not membership_groups:
                # Reported separately under directors_without_course_scope.
                continue
            results.append(
                {
                    "user_id": user.id,
                    "email": user.email,
                    "groups": sorted(membership_groups),
                }
            )
        return results

    def _directors_without_course_scope(self):
        results = []
        for user_id in self._dc_identity_users():
            user = User.objects.get(pk=user_id)
            effective = get_effective_school_responsibilities(user)
            if SchoolResponsibility.RESPONSIBILITY_DIRECTOR not in effective:
                continue
            has_membership = OperationalGroupMembership.objects.filter(
                user=user,
                role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
                group__is_active=True,
            ).exists()
            if not has_membership:
                results.append({"user_id": user.id, "email": user.email})
        return results

    def _assignments_null_class_group(self):
        # Should be empty after 0089 + CheckConstraint. Defensive check for
        # data tampering or replication that bypassed Django.
        qs = OperationalGroupCourseDirectorAssignment.objects.filter(
            class_group__isnull=True,
            is_active=True,
            status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
        ).select_related("group_course__course", "curricular_year", "director")
        return [
            {
                "id": row.id,
                "director_email": row.director.email,
                "course": str(row.group_course.course),
                "curricular_year": row.curricular_year.value,
            }
            for row in qs
        ]

    def _class_groups_without_director(self):
        active_assignment = OperationalGroupCourseDirectorAssignment.objects.filter(
            class_group_id=OuterRef("pk"),
            is_active=True,
            status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
        )
        qs = (
            ClassGroup.objects.filter(
                is_active=True,
                school_year__status=SchoolYear.STATUS_ACTIVE,
            )
            .annotate(has_director=Exists(active_assignment))
            .filter(has_director=False)
            .select_related("course", "school_year")
        )
        return [
            {
                "class_group_id": row.id,
                "code": row.code,
                "label": row.label or row.code,
                "course": str(row.course),
                "school_year": row.school_year.code,
                "curricular_year": row.curricular_year,
            }
            for row in qs
        ]

    def _class_groups_with_multiple_directors(self):
        qs = (
            OperationalGroupCourseDirectorAssignment.objects.filter(
                is_active=True,
                status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
                class_group__isnull=False,
            )
            .values("class_group_id")
            .annotate(director_count=Count("director_id", distinct=True))
            .filter(director_count__gt=1)
        )
        results = []
        for row in qs:
            class_group_id = row["class_group_id"]
            class_group = ClassGroup.objects.select_related("course", "school_year").get(pk=class_group_id)
            results.append(
                {
                    "class_group_id": class_group_id,
                    "code": class_group.code,
                    "course": str(class_group.course),
                    "school_year": class_group.school_year.code,
                    "director_count": row["director_count"],
                }
            )
        return results

    def _active_but_terminal_status(self):
        terminal = {
            OperationalGroupCourseDirectorAssignment.STATUS_REPLACED,
            OperationalGroupCourseDirectorAssignment.STATUS_ENDED,
        }
        qs = OperationalGroupCourseDirectorAssignment.objects.filter(
            is_active=True,
            status__in=terminal,
        ).select_related("director")
        return [
            {
                "id": row.id,
                "director_email": row.director.email,
                "status": row.status,
            }
            for row in qs
        ]
