from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class NotificationIdentity:
    metadata: dict
    dedupe_key_fields: tuple[str, ...]


def _id(value: Any) -> str:
    return str(value or "")


def _assignment(assignment) -> dict:
    internship = getattr(assignment, "internship", None)
    company = getattr(internship, "company", None)
    company_user = getattr(company, "user", None)
    enrollment = getattr(assignment, "enrollment", None)
    student_profile = getattr(enrollment, "student_profile", None)
    student_user = getattr(student_profile, "user", None)
    school_year = getattr(enrollment, "school_year", None)
    return {
        "assignment_id": _id(getattr(assignment, "id", "")),
        "student_user_id": _id(getattr(student_user, "id", "")),
        "company_id": _id(getattr(company, "id", "")),
        "company_user_id": _id(getattr(company_user, "id", "")),
        "school_year_id": _id(getattr(school_year, "id", "")),
    }


def assignment_operational_identity(assignment) -> NotificationIdentity:
    return NotificationIdentity(
        metadata=_assignment(assignment),
        dedupe_key_fields=("assignment_id",),
    )


def daily_log_rejected(entry) -> NotificationIdentity:
    return NotificationIdentity(
        metadata={
            **_assignment(entry.assignment),
            "daily_log_id": _id(getattr(entry, "daily_log_id", "")),
            "entry_id": _id(getattr(entry, "id", "")),
        },
        dedupe_key_fields=("assignment_id", "daily_log_id", "entry_id"),
    )


def exception_rejected(exception) -> NotificationIdentity:
    expected_day = exception.expected_day
    return NotificationIdentity(
        metadata={
            **_assignment(expected_day.assignment),
            "expected_day_id": _id(getattr(exception, "expected_day_id", "")),
            "exception_id": _id(getattr(exception, "id", "")),
        },
        dedupe_key_fields=("assignment_id", "expected_day_id", "exception_id"),
    )


def exception_decision(exception) -> NotificationIdentity:
    expected_day = exception.expected_day
    return NotificationIdentity(
        metadata={
            **_assignment(expected_day.assignment),
            "expected_day_id": _id(getattr(exception, "expected_day_id", "")),
            "exception_id": _id(getattr(exception, "id", "")),
            "compensation_expected_day_id": _id(getattr(exception, "compensation_expected_day_id", "")),
        },
        dedupe_key_fields=("assignment_id", "expected_day_id", "exception_id"),
    )


def final_evaluation_pending(assignment) -> NotificationIdentity:
    return NotificationIdentity(
        metadata=_assignment(assignment),
        dedupe_key_fields=("assignment_id", "company_id", "company_user_id"),
    )


def missing_daily_logs(assignment) -> NotificationIdentity:
    return assignment_operational_identity(assignment)


def internship_daily_log_missing(assignment) -> NotificationIdentity:
    return assignment_operational_identity(assignment)


def internship_daily_log_escalation(assignment) -> NotificationIdentity:
    return assignment_operational_identity(assignment)


def pending_daily_log_review(assignment) -> NotificationIdentity:
    return assignment_operational_identity(assignment)


def pending_exception(assignment) -> NotificationIdentity:
    return assignment_operational_identity(assignment)


def required_document_missing(assignment) -> NotificationIdentity:
    return assignment_operational_identity(assignment)


def ready_to_complete(assignment) -> NotificationIdentity:
    return assignment_operational_identity(assignment)
