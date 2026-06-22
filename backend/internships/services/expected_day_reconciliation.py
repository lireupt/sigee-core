from __future__ import annotations

from datetime import date as date_cls

from internships.models import (
    InternshipAssignment,
    InternshipDailyLogEntry,
    InternshipExpectedDayException,
    InternshipExpectedLogDay,
)


def is_expected_day_missing(expected_date, today) -> bool:
    return expected_date < today


def _expected_status_from_entry(entry):
    if entry is None:
        return None
    if entry.status == InternshipDailyLogEntry.STATUS_APPROVED:
        return InternshipExpectedLogDay.STATUS_APPROVED
    if entry.status in {
        InternshipDailyLogEntry.STATUS_SUBMITTED,
        InternshipDailyLogEntry.STATUS_NEEDS_CHANGES,
        InternshipDailyLogEntry.STATUS_REOPENED,
    }:
        return InternshipExpectedLogDay.STATUS_SUBMITTED
    return InternshipExpectedLogDay.STATUS_PENDING


def get_expected_day_effective_status(expected_day, *, entry=None, today=None):
    exception = getattr(expected_day, "exception", None)
    if exception is not None and exception.status == InternshipExpectedDayException.STATUS_APPROVED:
        if exception.exception_type == InternshipExpectedDayException.TYPE_NON_REQUIRED:
            return InternshipExpectedLogDay.STATUS_NOT_REQUIRED
        if exception.exception_type == InternshipExpectedDayException.TYPE_ABSENCE:
            return InternshipExpectedLogDay.STATUS_EXCUSED

    if entry is not None:
        # A confirmed absence (company/tutor attendance call) means the day did
        # not actually happen: it stops counting as fulfilled and surfaces as a
        # missing/falta day regardless of the pedagogical status. A subsequently
        # approved absence justification (exception) above takes precedence and
        # turns it into EXCUSED.
        if entry.attendance_status == InternshipDailyLogEntry.ATTENDANCE_ABSENT:
            return InternshipExpectedLogDay.STATUS_MISSING
        return _expected_status_from_entry(entry)

    if not is_expected_day_missing(expected_day.expected_date, today):
        return InternshipExpectedLogDay.STATUS_PENDING

    # The day is in the past with no entry. Normally that means MISSING, but a
    # day created by a retroactive planning correction stays PENDING while its
    # regularization window is still open, so the student can still backfill it
    # without it counting as an absence or triggering reminders.
    until = getattr(expected_day, "retroactive_regularization_until", None)
    if (
        getattr(expected_day, "created_by_retroactive_planning", False)
        and until is not None
        and today <= until
    ):
        return InternshipExpectedLogDay.STATUS_PENDING

    return InternshipExpectedLogDay.STATUS_MISSING


def reconcile_expected_days_for_assignment(assignment, *, today=None):
    today = today or date_cls.today()
    expected_days = list(
        assignment.expected_log_days.select_related("entry", "exception").order_by("expected_date", "id")
    )
    if not expected_days:
        return []

    entries_by_date = {
        item.entry_date: item
        for item in InternshipDailyLogEntry.objects.filter(assignment=assignment).order_by("-updated_at", "-created_at")
    }

    dirty_rows = []
    for row in expected_days:
        entry = entries_by_date.get(row.expected_date)
        target_entry_id = getattr(entry, "id", None)
        target_status = get_expected_day_effective_status(row, entry=entry, today=today)

        update_fields = []
        if row.entry_id != target_entry_id:
            row.entry = entry
            update_fields.append("entry")
        if row.status != target_status:
            row.status = target_status
            update_fields.append("status")
        if update_fields:
            row.save(update_fields=update_fields + ["updated_at"])
            dirty_rows.append(row)
        if entry is not None:
            entry_update_fields = []
            if entry.expected_day_id != row.id:
                entry.expected_day = row
                entry_update_fields.append("expected_day")
            target_source = (
                InternshipDailyLogEntry.SOURCE_COMPENSATION
                if row.source_type == InternshipExpectedLogDay.SOURCE_COMPENSATION
                else InternshipDailyLogEntry.SOURCE_PLANNED
            )
            if entry.source_type != target_source:
                entry.source_type = target_source
                entry_update_fields.append("source_type")
            if entry_update_fields:
                InternshipDailyLogEntry.objects.filter(pk=entry.pk).update(
                    expected_day=entry.expected_day,
                    source_type=entry.source_type,
                )

    return dirty_rows


def reconcile_expected_days_for_internship(internship, *, today=None) -> int:
    count = 0
    assignments = internship.assignments.all().select_related("internship")
    for assignment in assignments:
        count += len(reconcile_expected_days_for_assignment(assignment, today=today))
    return count


def reconcile_expected_days_for_student(student, *, today=None) -> int:
    count = 0
    assignments = InternshipAssignment.objects.filter(
        enrollment__student_profile__user=student
    ).select_related("internship")
    for assignment in assignments:
        count += len(reconcile_expected_days_for_assignment(assignment, today=today))
    return count


def count_missing_expected_days(assignment) -> int:
    return assignment.expected_log_days.filter(status=InternshipExpectedLogDay.STATUS_MISSING).count()


def count_submitted_expected_days(assignment) -> int:
    return assignment.expected_log_days.filter(status=InternshipExpectedLogDay.STATUS_SUBMITTED).count()


def count_approved_expected_days(assignment) -> int:
    return assignment.expected_log_days.filter(status=InternshipExpectedLogDay.STATUS_APPROVED).count()
