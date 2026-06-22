from datetime import date
from io import StringIO

import pytest
from django.core.management import call_command

from internships.services.missing_day_notification_policy import apply_missing_day_notification_policy
from internships.tests.test_missing_day_reminders import _mk_assignment, _mk_school_year
from internships.models import InternshipDailyLogEntry, InternshipDailyLogReminder
from users.models import Notification


@pytest.mark.django_db
def test_policy_does_not_send_same_assignment_reminder_twice_in_same_day():
    assignment = _mk_assignment(
        final_start=date(2025, 10, 6),
        final_end=date(2025, 10, 6),
        schedule_days=[{"weekday": "mon", "expected_hours": 7, "is_active": True}],
    )

    first = apply_missing_day_notification_policy(assignment, today=date(2025, 10, 7))
    second = apply_missing_day_notification_policy(assignment, today=date(2025, 10, 7))

    assert first["student_reminder"] is not None
    assert second["student_reminder"] is None
    assert second["skipped_by_cadence"] is True
    assert InternshipDailyLogReminder.objects.count() == 1
    assert Notification.objects.filter(type="internship_daily_log_missing").count() == 1


@pytest.mark.django_db
def test_policy_resends_next_day_if_missing_persists():
    assignment = _mk_assignment(
        final_start=date(2025, 10, 6),
        final_end=date(2025, 10, 6),
        schedule_days=[{"weekday": "mon", "expected_hours": 7, "is_active": True}],
    )

    first = apply_missing_day_notification_policy(assignment, today=date(2025, 10, 7))
    second = apply_missing_day_notification_policy(assignment, today=date(2025, 10, 8))

    assert first["student_reminder"] is not None
    assert second["student_reminder"] is not None
    assert InternshipDailyLogReminder.objects.count() == 2
    assert Notification.objects.filter(type="internship_daily_log_missing").count() == 1


@pytest.mark.django_db
def test_policy_triggers_director_escalation_at_three_missing_days():
    assignment = _mk_assignment(
        final_start=date(2025, 10, 6),
        final_end=date(2025, 10, 8),
        schedule_days=[
            {"weekday": "mon", "expected_hours": 7, "is_active": True},
            {"weekday": "tue", "expected_hours": 7, "is_active": True},
            {"weekday": "wed", "expected_hours": 6, "is_active": True},
        ],
    )

    result = apply_missing_day_notification_policy(assignment, today=date(2025, 10, 9))

    assert result["student_reminder"] is not None
    assert result["director_notifications_sent"] == 1
    director_note = Notification.objects.get(type="internship_daily_log_escalation")
    assert director_note.recipient == assignment.proposed_by
    assert director_note.message == "O aluno Ana Aluno tem 3 sumários diários de estágio em falta."
    assert director_note.link == f"/director/daily-logs/assignments/{assignment.id}"
    assert director_note.metadata["assignment_id"] == str(assignment.id)


@pytest.mark.django_db
def test_policy_does_not_repeat_identical_director_escalation():
    assignment = _mk_assignment(
        final_start=date(2025, 10, 6),
        final_end=date(2025, 10, 8),
        schedule_days=[
            {"weekday": "mon", "expected_hours": 7, "is_active": True},
            {"weekday": "tue", "expected_hours": 7, "is_active": True},
            {"weekday": "wed", "expected_hours": 6, "is_active": True},
        ],
    )

    first = apply_missing_day_notification_policy(assignment, today=date(2025, 10, 9))
    second = apply_missing_day_notification_policy(assignment, today=date(2025, 10, 10))

    assert first["director_notifications_sent"] == 1
    assert second["director_notifications_sent"] == 0
    assert Notification.objects.filter(type="internship_daily_log_escalation").count() == 1


@pytest.mark.django_db
def test_policy_re_escalates_when_missing_count_increases():
    assignment = _mk_assignment(
        final_start=date(2025, 10, 6),
        final_end=date(2025, 10, 10),
        schedule_days=[
            {"weekday": "mon", "expected_hours": 7, "is_active": True},
            {"weekday": "tue", "expected_hours": 7, "is_active": True},
            {"weekday": "wed", "expected_hours": 6, "is_active": True},
            {"weekday": "thu", "expected_hours": 6, "is_active": True},
            {"weekday": "fri", "expected_hours": 6, "is_active": True},
        ],
    )

    first = apply_missing_day_notification_policy(assignment, today=date(2025, 10, 9))
    second = apply_missing_day_notification_policy(assignment, today=date(2025, 10, 11))

    assert first["director_notifications_sent"] == 1
    assert second["director_notifications_sent"] == 0
    assert Notification.objects.filter(type="internship_daily_log_escalation").count() == 1
    assert Notification.objects.get(type="internship_daily_log_escalation").message == (
        "O aluno Ana Aluno tem 5 sumários diários de estágio em falta."
    )


@pytest.mark.django_db
def test_management_command_uses_policy_and_reports_counts():
    school_year = _mk_school_year()
    _cadence = _mk_assignment(
        final_start=date(2025, 10, 6),
        final_end=date(2025, 10, 6),
        schedule_days=[{"weekday": "mon", "expected_hours": 7, "is_active": True}],
        school_year=school_year,
    )
    severe = _mk_assignment(
        final_start=date(2025, 10, 6),
        final_end=date(2025, 10, 8),
        schedule_days=[
            {"weekday": "mon", "expected_hours": 7, "is_active": True},
            {"weekday": "tue", "expected_hours": 7, "is_active": True},
            {"weekday": "wed", "expected_hours": 6, "is_active": True},
        ],
        school_year=school_year,
    )

    apply_missing_day_notification_policy(severe, today=date.today())

    out = StringIO()
    call_command("send_missing_day_reminders", stdout=out)
    output = out.getvalue()

    assert "checked=2" in output
    assert "student_reminders_sent=" in output
    assert "director_notifications_sent=" in output
    assert "skipped_by_cadence=" in output


@pytest.mark.django_db
def test_student_summary_exposes_last_reminder_and_escalation_threshold():
    assignment = _mk_assignment(
        final_start=date(2025, 10, 6),
        final_end=date(2025, 10, 8),
        schedule_days=[
            {"weekday": "mon", "expected_hours": 7, "is_active": True},
            {"weekday": "tue", "expected_hours": 7, "is_active": True},
            {"weekday": "wed", "expected_hours": 6, "is_active": True},
        ],
    )
    apply_missing_day_notification_policy(assignment, today=date(2025, 10, 9))

    from rest_framework.test import APIClient

    client = APIClient()
    client.force_authenticate(user=assignment.enrollment.student_profile.user)
    response = client.get("/api/daily-logs/me/")

    assert response.status_code == 200
    assert response.data["escalation_threshold_reached"] is True
    assert response.data["last_reminder_sent_at"] is not None


@pytest.mark.django_db
def test_director_summary_exposes_students_with_3plus_missing_days_count():
    assignment = _mk_assignment(
        final_start=date(2025, 10, 6),
        final_end=date(2025, 10, 8),
        schedule_days=[
            {"weekday": "mon", "expected_hours": 7, "is_active": True},
            {"weekday": "tue", "expected_hours": 7, "is_active": True},
            {"weekday": "wed", "expected_hours": 6, "is_active": True},
        ],
    )
    apply_missing_day_notification_policy(assignment, today=date(2025, 10, 9))

    from rest_framework.test import APIClient

    client = APIClient()
    client.force_authenticate(user=assignment.proposed_by)
    response = client.get("/api/director/daily-log-entries/summary/")

    assert response.status_code == 200
    assert response.data["students_with_3plus_missing_days_count"] == 1
