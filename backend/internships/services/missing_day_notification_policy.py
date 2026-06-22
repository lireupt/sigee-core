from __future__ import annotations

from datetime import date as date_cls, datetime, time

from django.utils import timezone

from internships.models import InternshipExpectedLogDay
from internships.services.expected_day_reconciliation import reconcile_expected_days_for_assignment
from internships.services.missing_day_reminders import (
    STUDENT_DAILY_LOG_LINK,
    get_missing_expected_days_for_assignment,
    process_missing_day_reminders_for_assignment,
)
from users.models import Notification
from users.services import notification_identities
from users.services.notification_targets import director_assignment_daily_logs_url
from users.services.notification_types import NotificationType
from users.services.notifications import assignment_operational_director_users, create_notifications

DIRECTOR_NOTIFICATION_TYPE = NotificationType.INTERNSHIP_DAILY_LOG_ESCALATION
ESCALATION_THRESHOLD = 3


def _local_day(value):
    if value is None:
        return None
    if hasattr(value, "date"):
        return timezone.localtime(value).date()
    return value


def _timestamp_for_policy_day(today):
    naive = datetime.combine(today, time(hour=12, minute=0))
    if timezone.is_naive(naive):
        return timezone.make_aware(naive, timezone.get_current_timezone())
    return naive


def _current_missing_snapshot(assignment):
    missing_days = list(get_missing_expected_days_for_assignment(assignment))
    snapshot = [item.expected_date.isoformat() for item in missing_days]
    return missing_days, snapshot


def _latest_sent_reminder(assignment):
    return assignment.daily_log_reminders.filter(status="sent").order_by("-sent_at", "-id").first()


def _should_send_student_reminder(assignment, *, today, snapshot):
    latest_sent = _latest_sent_reminder(assignment)
    if latest_sent is None:
        return True, False, latest_sent
    same_day = _local_day(latest_sent.sent_at) == today
    if latest_sent.missing_dates_snapshot == snapshot and same_day:
        return False, True, latest_sent
    if same_day and len(snapshot) <= latest_sent.missing_count:
        return False, True, latest_sent
    return True, False, latest_sent


def _director_recipients(assignment):
    return assignment_operational_director_users(assignment)


def _latest_director_escalation(recipient, *, assignment):
    return (
        Notification.objects.filter(
            recipient=recipient,
            type=DIRECTOR_NOTIFICATION_TYPE,
            link=director_assignment_daily_logs_url(assignment),
        )
        .order_by("-created_at", "-id")
        .first()
    )


def _should_send_director_escalation(assignment, *, today, missing_count):
    if missing_count < ESCALATION_THRESHOLD:
        return False
    recipients = _director_recipients(assignment)
    if not recipients:
        return False
    for recipient in recipients:
        latest = _latest_director_escalation(recipient, assignment=assignment)
        if latest is None:
            return True
        same_day = _local_day(latest.created_at) == today
        previous_count = 0
        parts = (latest.message or "").split()
        for part in parts:
            if part.isdigit():
                previous_count = int(part)
                break
        if same_day and missing_count <= previous_count:
            continue
        if missing_count > previous_count:
            return True
    return False


def _notify_directors(assignment, *, missing_count):
    student = assignment.enrollment.student_profile.user
    full_name = (student.get_full_name() or "").strip() or student.email
    identity = notification_identities.internship_daily_log_escalation(assignment)
    notifications = create_notifications(
        recipients=_director_recipients(assignment),
        notification_type=DIRECTOR_NOTIFICATION_TYPE,
        title="Aluno com atraso no estágio",
        message=f"O aluno {full_name} tem {missing_count} sumários diários de estágio em falta.",
        link=director_assignment_daily_logs_url(assignment),
        send_email=False,
        dedupe_unread=True,
        metadata=identity.metadata,
        dedupe_key_fields=identity.dedupe_key_fields,
    )
    return notifications


def apply_missing_day_notification_policy(assignment, *, today=None):
    today = today or date_cls.today()
    reconcile_expected_days_for_assignment(assignment, today=today)
    missing_days, snapshot = _current_missing_snapshot(assignment)
    if not snapshot:
        return {
            "student_reminder": None,
            "director_notifications_sent": 0,
            "skipped_by_cadence": False,
            "missing_count": 0,
        }

    should_send_student, skipped_by_cadence, latest_sent = _should_send_student_reminder(
        assignment,
        today=today,
        snapshot=snapshot,
    )
    student_reminder = None
    if should_send_student:
        if latest_sent and latest_sent.missing_dates_snapshot == snapshot:
            latest_sent.status = "superseded"
            latest_sent.save(update_fields=["status", "updated_at"])
        student_reminder = process_missing_day_reminders_for_assignment(assignment, today=today)
        if student_reminder and _local_day(student_reminder.sent_at) != today:
            student_reminder.sent_at = _timestamp_for_policy_day(today)
            student_reminder.save(update_fields=["sent_at", "updated_at"])

    director_notifications_sent = 0
    if _should_send_director_escalation(assignment, today=today, missing_count=len(snapshot)):
        director_notifications = _notify_directors(assignment, missing_count=len(snapshot))
        if director_notifications:
            target_created_at = _timestamp_for_policy_day(today)
            Notification.objects.filter(id__in=[item.id for item in director_notifications]).update(created_at=target_created_at)
        director_notifications_sent = len(director_notifications)

    return {
        "student_reminder": student_reminder,
        "director_notifications_sent": director_notifications_sent,
        "skipped_by_cadence": skipped_by_cadence and student_reminder is None,
        "missing_count": len(snapshot),
        "escalation_threshold_reached": len(snapshot) >= ESCALATION_THRESHOLD,
        "student_link": STUDENT_DAILY_LOG_LINK,
    }


def apply_missing_day_notification_policy_batch(*, today=None):
    checked = 0
    student_reminders_sent = 0
    director_notifications_sent = 0
    skipped_by_cadence = 0
    assignments = (
        InternshipExpectedLogDay.objects.values_list("assignment_id", flat=True)
        .distinct()
    )
    from internships.models import InternshipAssignment

    for assignment in (
        InternshipAssignment.objects.filter(
            id__in=assignments,
            status=InternshipAssignment.STATUS_ACCEPTED,
        )
        .select_related("internship", "enrollment__course", "enrollment__school_year", "enrollment__student_profile__user")
    ):
        checked += 1
        result = apply_missing_day_notification_policy(assignment, today=today)
        if result["student_reminder"] is not None:
            student_reminders_sent += 1
        if result["director_notifications_sent"]:
            director_notifications_sent += result["director_notifications_sent"]
        if result["skipped_by_cadence"]:
            skipped_by_cadence += 1
    return {
        "checked": checked,
        "student_reminders_sent": student_reminders_sent,
        "director_notifications_sent": director_notifications_sent,
        "skipped_by_cadence": skipped_by_cadence,
    }
