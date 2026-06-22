from __future__ import annotations

from datetime import date as date_cls
from datetime import timedelta
from decimal import Decimal

from django.db import transaction

from internships.models import (
    InternshipAssignment,
    InternshipDailyLogEntry,
    InternshipExpectedLogDay,
)
from internships.services.planning import get_final_planning_state, internship_has_real_daily_log_execution
from internships.utils.schedule import get_internship_schedule_days


def _schedule_map_for_assignment(assignment: InternshipAssignment) -> dict[str, Decimal]:
    internship = assignment.internship
    schedule_days = get_internship_schedule_days(internship, "final")
    active_days = [item for item in schedule_days if item.get("is_active")]
    if not active_days:
        return {}
    return {
        item["weekday"]: Decimal(str(item["expected_hours"]))
        for item in active_days
    }


def generate_expected_days_for_assignment(
    assignment: InternshipAssignment,
    *,
    refresh: bool = False,
    retroactive_until=None,
    retroactive_reason: str = "",
    today=None,
) -> list[InternshipExpectedLogDay]:
    """Generate (or refresh) the planned expected days for an assignment.

    When ``retroactive_until`` is provided, expected days that fall *before*
    ``today`` are flagged as retroactive planning corrections and carry a
    regularization deadline, so reconciliation does not mark them as missing
    (and no reminders fire) while the student is still allowed to backfill.
    """
    internship = assignment.internship
    final_state = get_final_planning_state(internship=internship)
    if not final_state["is_complete"]:
        return []
    start_date = internship.final_start_date
    end_date = internship.final_end_date
    if not start_date or not end_date or start_date > end_date:
        return []

    schedule_map = _schedule_map_for_assignment(assignment)
    if not schedule_map:
        return []
    is_retroactive = retroactive_until is not None
    # A normal refresh is unsafe once real daily-log entries exist and is
    # skipped. A retroactive correction is allowed to proceed: it only adds the
    # missing earlier days (existing days and their entries are preserved by the
    # get_or_create + entry-guarded update logic below).
    if refresh and not is_retroactive and internship_has_real_daily_log_execution(internship=internship):
        return []

    today = today or date_cls.today()

    # Dates that already carry a real daily-log entry must never be re-flagged
    # as retroactive nor otherwise disturbed, even if the expected day has not
    # been reconciled (``expected_day.entry``) yet.
    entry_dates: set = set()
    if is_retroactive:
        entry_dates = set(
            InternshipDailyLogEntry.objects.filter(assignment=assignment).values_list(
                "entry_date", flat=True
            )
        )

    daily_log = getattr(assignment, "daily_log", None)
    created_ids = []
    with transaction.atomic():
        expected_dates = set()
        current = start_date
        while current <= end_date:
            weekday_code = current.strftime("%a").lower()[:3]
            expected_hours = schedule_map.get(weekday_code)
            if expected_hours is not None:
                expected_dates.add(current)
                day_is_retroactive = (
                    is_retroactive and current < today and current not in entry_dates
                )
                defaults = {
                    "daily_log": daily_log,
                    "expected_hours": expected_hours,
                    "source_weekday": weekday_code,
                    "source_type": InternshipExpectedLogDay.SOURCE_PLANNED,
                    "status": InternshipExpectedLogDay.STATUS_PENDING,
                }
                if day_is_retroactive:
                    defaults["created_by_retroactive_planning"] = True
                    defaults["retroactive_regularization_until"] = retroactive_until
                    defaults["retroactive_planning_reason"] = retroactive_reason
                row, created = InternshipExpectedLogDay.objects.get_or_create(
                    assignment=assignment,
                    expected_date=current,
                    defaults=defaults,
                )
                if not created:
                    dirty = []
                    if daily_log and row.daily_log_id is None:
                        row.daily_log = daily_log
                        dirty.append("daily_log")
                    if row.expected_hours != expected_hours:
                        row.expected_hours = expected_hours
                        dirty.append("expected_hours")
                    if row.source_weekday != weekday_code:
                        row.source_weekday = weekday_code
                        dirty.append("source_weekday")
                    # Only (re)flag retroactive days that have no real entry yet;
                    # never disturb days the student already submitted.
                    if day_is_retroactive and row.entry_id is None:
                        if not row.created_by_retroactive_planning:
                            row.created_by_retroactive_planning = True
                            dirty.append("created_by_retroactive_planning")
                        if row.retroactive_regularization_until != retroactive_until:
                            row.retroactive_regularization_until = retroactive_until
                            dirty.append("retroactive_regularization_until")
                        if row.retroactive_planning_reason != retroactive_reason:
                            row.retroactive_planning_reason = retroactive_reason
                            dirty.append("retroactive_planning_reason")
                    if dirty:
                        row.save(update_fields=dirty + ["updated_at"])
                created_ids.append(row.id)
            current += timedelta(days=1)

        if refresh:
            InternshipExpectedLogDay.objects.filter(
                assignment=assignment,
                entry__isnull=True,
            ).exclude(expected_date__in=expected_dates).delete()

    return list(
        InternshipExpectedLogDay.objects.filter(pk__in=created_ids).order_by("expected_date", "id")
    )


def generate_expected_days_for_internship_assignments(
    internship,
    *,
    refresh: bool = False,
    retroactive_until=None,
    retroactive_reason: str = "",
    today=None,
) -> int:
    count = 0
    assignments = internship.assignments.filter(
        status=InternshipAssignment.STATUS_ACCEPTED
    ).select_related("daily_log", "internship")
    for assignment in assignments:
        count += len(
            generate_expected_days_for_assignment(
                assignment,
                refresh=refresh,
                retroactive_until=retroactive_until,
                retroactive_reason=retroactive_reason,
                today=today,
            )
        )
    return count


def get_expected_days_for_assignment(assignment: InternshipAssignment):
    return assignment.expected_log_days.select_related("daily_log", "entry").order_by("expected_date", "id")


def count_expected_days(assignment: InternshipAssignment) -> int:
    return get_expected_days_for_assignment(assignment).count()


def count_expected_hours(assignment: InternshipAssignment) -> Decimal:
    total = Decimal("0")
    for item in get_expected_days_for_assignment(assignment):
        total += Decimal(item.expected_hours or 0)
    return total
