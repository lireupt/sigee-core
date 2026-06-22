from __future__ import annotations

from datetime import date as date_cls

from django.db import transaction

from internships.models import InternshipAssignment, InternshipDailyLogReminder, InternshipExpectedLogDay
from internships.services.expected_day_reconciliation import reconcile_expected_days_for_assignment
from users.services import notification_identities
from users.services.notification_targets import student_daily_log_url
from users.services.notification_types import NotificationType
from users.services.notifications import create_notifications

STUDENT_DAILY_LOG_LINK = student_daily_log_url()
NOTIFICATION_TYPE = NotificationType.INTERNSHIP_DAILY_LOG_MISSING


def get_missing_expected_days_for_assignment(assignment):
    return assignment.expected_log_days.filter(status=InternshipExpectedLogDay.STATUS_MISSING).order_by("expected_date", "id")


def _snapshot_missing_dates(missing_days) -> list[str]:
    return [item.expected_date.isoformat() for item in missing_days]


def _build_reminder_content(missing_days):
    missing_count = len(missing_days)
    if missing_count == 1:
        missing_date = missing_days[0].expected_date.strftime("%d/%m/%Y")
        return (
            InternshipDailyLogReminder.TYPE_MISSING_SINGLE,
            "Sumário diário em falta",
            f"Falta preencher o sumário diário de estágio do dia {missing_date}.",
        )
    return (
        InternshipDailyLogReminder.TYPE_MISSING_MULTIPLE,
        "Sumários diários em falta",
        f"Tem {missing_count} sumários diários de estágio em falta.",
    )


def process_missing_day_reminders_for_assignment(assignment, *, today=None):
    today = today or date_cls.today()
    reconcile_expected_days_for_assignment(assignment, today=today)
    missing_days = list(get_missing_expected_days_for_assignment(assignment))
    if not missing_days:
        return None

    snapshot = _snapshot_missing_dates(missing_days)
    latest_sent = assignment.daily_log_reminders.filter(status=InternshipDailyLogReminder.STATUS_SENT).first()
    if latest_sent and latest_sent.missing_dates_snapshot == snapshot:
        return None

    reminder_type, title, message = _build_reminder_content(missing_days)
    student = assignment.enrollment.student_profile.user
    identity = notification_identities.internship_daily_log_missing(assignment)

    with transaction.atomic():
        if latest_sent:
            latest_sent.status = InternshipDailyLogReminder.STATUS_SUPERSEDED
            latest_sent.save(update_fields=["status", "updated_at"])

        create_notifications(
            recipients=[student],
            notification_type=NOTIFICATION_TYPE,
            title=title,
            message=message,
            link=STUDENT_DAILY_LOG_LINK,
            send_email=False,
            dedupe_unread=True,
            metadata=identity.metadata,
            dedupe_key_fields=identity.dedupe_key_fields,
        )
        return InternshipDailyLogReminder.objects.create(
            assignment=assignment,
            student=student,
            reminder_type=reminder_type,
            missing_dates_snapshot=snapshot,
            missing_count=len(snapshot),
            channel=InternshipDailyLogReminder.CHANNEL_IN_APP,
            status=InternshipDailyLogReminder.STATUS_SENT,
        )


def process_missing_day_reminders(*, today=None):
    checked = 0
    sent = 0
    skipped = 0
    assignments = (
        InternshipAssignment.objects.filter(
            status=InternshipAssignment.STATUS_ACCEPTED,
            expected_log_days__isnull=False,
        )
        .select_related("internship", "enrollment__student_profile__user")
        .distinct()
    )
    for assignment in assignments:
        checked += 1
        reminder = process_missing_day_reminders_for_assignment(assignment, today=today)
        if reminder:
            sent += 1
        else:
            skipped += 1
    return {"checked": checked, "reminders_sent": sent, "skipped": skipped}
