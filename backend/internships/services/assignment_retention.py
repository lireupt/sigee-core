from __future__ import annotations

from datetime import datetime, time

from django.conf import settings
from django.utils import timezone

from core import audit as domain_audit
from internships.models import InternshipAssignment


DEFAULT_ASSIGNMENT_RETENTION_MONTHS = 12
ARCHIVABLE_ASSIGNMENT_STATUSES = {
    InternshipAssignment.STATUS_COMPLETED,
    InternshipAssignment.STATUS_CLOSED_EARLY,
}


def _add_months(value, months):
    month = value.month - 1 + months
    year = value.year + month // 12
    month = month % 12 + 1
    day = min(
        value.day,
        29 if month == 2 and year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
        else 28 if month == 2
        else 30 if month in {4, 6, 9, 11}
        else 31,
    )
    return value.replace(year=year, month=month, day=day)


def assignment_retention_months():
    return int(getattr(settings, "ASSIGNMENT_RETENTION_MONTHS", DEFAULT_ASSIGNMENT_RETENTION_MONTHS))


def calculate_assignment_retention_expiry(assignment, *, months=None):
    school_year = getattr(getattr(assignment, "enrollment", None), "school_year", None)
    if not school_year or not getattr(school_year, "ends_on", None):
        return None

    months = assignment_retention_months() if months is None else int(months)
    expires_date = _add_months(school_year.ends_on, months)
    expires_at = datetime.combine(expires_date, time.max)
    if timezone.is_naive(expires_at):
        expires_at = timezone.make_aware(expires_at, timezone.get_current_timezone())
    return expires_at


def apply_assignment_retention_expiry(assignment, *, save=True, months=None):
    if assignment.status not in ARCHIVABLE_ASSIGNMENT_STATUSES:
        return assignment

    assignment.retention_expires_at = calculate_assignment_retention_expiry(assignment, months=months)
    if save:
        assignment.save(update_fields=["retention_expires_at"])
    return assignment


def archive_expired_completed_assignments(*, actor=None, now=None, dry_run=False):
    now = now or timezone.now()
    queryset = InternshipAssignment.objects.select_related(
        "internship",
        "enrollment",
        "enrollment__school_year",
        "enrollment__course",
    ).filter(
        status__in=ARCHIVABLE_ASSIGNMENT_STATUSES,
        retention_expires_at__lt=now,
        archived_at__isnull=True,
    )
    assignment_ids = list(queryset.values_list("id", flat=True))

    if dry_run:
        return {"archived": 0, "candidates": len(assignment_ids), "assignment_ids": [str(item) for item in assignment_ids]}

    archived_at = now
    archived_count = 0
    for assignment in queryset:
        assignment.archived_at = archived_at
        assignment.save(update_fields=["archived_at"])
        archived_count += 1
        domain_audit.log(
            "assignment_archived",
            actor=actor,
            entity=assignment,
            metadata={
                "assignment_id": str(assignment.id),
                "retention_expires_at": assignment.retention_expires_at.isoformat()
                if assignment.retention_expires_at
                else None,
                "archived_at": archived_at.isoformat(),
            },
        )

    return {"archived": archived_count, "candidates": len(assignment_ids), "assignment_ids": [str(item) for item in assignment_ids]}


def delete_assignment_data(assignment_id):
    raise NotImplementedError("Assignment data deletion is reserved for a future retention phase.")
