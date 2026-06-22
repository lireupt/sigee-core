from datetime import date, timedelta
from decimal import Decimal
from io import StringIO

import pytest
from django.core.management import call_command
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import (
    Internship,
    InternshipAssignment,
    InternshipDailyLogEntry,
    InternshipDailyLogReminder,
)
from internships.services.missing_day_reminders import process_missing_day_reminders_for_assignment
from internships.utils.schedule import replace_internship_schedule_days
from tests.helpers.director_scope import assign_director_to_course, ensure_class_group
from users.models import (
    CompanyCourseScope,
    CompanyProfile,
    CompanySchoolYearActivation,
    Course,
    Notification,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    User,
)


def _mk_school_year():
    suffix = SchoolYear.objects.count() + 1
    return SchoolYear.objects.create(
        code=f"2025/2026-{suffix}",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )


def _mk_assignment(*, final_start, final_end, schedule_days, school_year=None):
    school_year = school_year or _mk_school_year()
    course = Course.objects.create(name="TIS", code=f"TIS-{User.objects.count() + 1}")

    company_user = User.objects.create_user(
        username=f"company_{User.objects.count()}",
        email=f"company_{User.objects.count()}@company.com",
        role="company",
        password="pass",
    )
    company = CompanyProfile.objects.create(
        user=company_user,
        nif=f"{850000000 + User.objects.count():09d}",
        legal_name="Empresa",
        company_email=company_user.email,
        contact_name="Contact",
        contact_email="contact@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    CompanyCourseScope.objects.create(company=company, course=course, school_year=school_year, is_active=True)
    CompanySchoolYearActivation.objects.create(company=company, school_year=school_year, is_active=True)

    director = User.objects.create_user(
        username=f"director_{User.objects.count()}",
        email=f"director_{User.objects.count()}@escola.example",
        role="director",
        password="pass",
    )
    assign_director_to_course(
        director,
        course,
        school_year=school_year,
        curricular_year=3,
        class_group_code="A",
        group_name=f"Grupo {User.objects.count()}",
    )

    student = User.objects.create_user(
        username=f"student_{User.objects.count()}",
        email=f"student_{User.objects.count()}@escola.example",
        role="student",
        password="pass",
        first_name="Ana",
        last_name="Aluno",
    )
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
    cg = ensure_class_group(course, school_year=school_year, curricular_year=3, code="A")
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=school_year,
        course=course,
        class_group="A",
        class_group_ref=cg,
        curricular_year=3,
    )

    internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        title="Lembretes",
        description="Desc",
        location="Cidade Exemplo",
        slots=1,
        status=Internship.STATUS_APPROVED,
        final_start_date=final_start,
        final_end_date=final_end,
        final_weekdays=[item["weekday"] for item in schedule_days if item["is_active"]],
        final_time_start="09:00",
        final_time_end="17:00",
        final_break_minutes=60,
        final_total_minutes=420,
        required_total_minutes=420,
    )
    replace_internship_schedule_days(internship, "final", schedule_days)
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    return assignment


@pytest.mark.django_db
def test_one_missing_day_sends_single_reminder():
    assignment = _mk_assignment(
        final_start=date(2025, 10, 6),
        final_end=date(2025, 10, 6),
        schedule_days=[{"weekday": "mon", "expected_hours": Decimal("7.0"), "is_active": True}],
    )

    reminder = process_missing_day_reminders_for_assignment(assignment, today=date(2025, 10, 7))

    assert reminder is not None
    assert reminder.reminder_type == InternshipDailyLogReminder.TYPE_MISSING_SINGLE
    assert reminder.missing_count == 1
    assert reminder.missing_dates_snapshot == ["2025-10-06"]
    notification = Notification.objects.get(type="internship_daily_log_missing")
    assert notification.recipient == assignment.enrollment.student_profile.user
    assert notification.title == "Sumário diário em falta"
    assert notification.message == "Falta preencher o sumário diário de estágio do dia 06/10/2025."
    assert notification.link == "/student/daily-log"
    assert notification.metadata["assignment_id"] == str(assignment.id)


@pytest.mark.django_db
def test_multiple_missing_days_send_aggregated_reminder():
    assignment = _mk_assignment(
        final_start=date(2025, 10, 6),
        final_end=date(2025, 10, 8),
        schedule_days=[
            {"weekday": "mon", "expected_hours": Decimal("7.0"), "is_active": True},
            {"weekday": "tue", "expected_hours": Decimal("7.0"), "is_active": True},
            {"weekday": "wed", "expected_hours": Decimal("6.0"), "is_active": True},
        ],
    )

    reminder = process_missing_day_reminders_for_assignment(assignment, today=date(2025, 10, 9))

    assert reminder is not None
    assert reminder.reminder_type == InternshipDailyLogReminder.TYPE_MISSING_MULTIPLE
    assert reminder.missing_count == 3
    assert Notification.objects.get(type="internship_daily_log_missing").message == "Tem 3 sumários diários de estágio em falta."


@pytest.mark.django_db
def test_no_missing_days_sends_no_reminder():
    assignment = _mk_assignment(
        final_start=date(2025, 10, 6),
        final_end=date(2025, 10, 6),
        schedule_days=[{"weekday": "mon", "expected_hours": Decimal("7.0"), "is_active": True}],
    )
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=date(2025, 10, 6),
        hours=7,
        activities_summary="Dia",
        status=InternshipDailyLogEntry.STATUS_SUBMITTED,
    )

    reminder = process_missing_day_reminders_for_assignment(assignment, today=date(2025, 10, 7))

    assert reminder is None
    assert InternshipDailyLogReminder.objects.count() == 0
    assert Notification.objects.count() == 0


@pytest.mark.django_db
def test_same_missing_set_does_not_send_duplicate_reminder():
    assignment = _mk_assignment(
        final_start=date(2025, 10, 6),
        final_end=date(2025, 10, 6),
        schedule_days=[{"weekday": "mon", "expected_hours": Decimal("7.0"), "is_active": True}],
    )

    first = process_missing_day_reminders_for_assignment(assignment, today=date(2025, 10, 7))
    second = process_missing_day_reminders_for_assignment(assignment, today=date(2025, 10, 7))

    assert first is not None
    assert second is None
    assert InternshipDailyLogReminder.objects.count() == 1
    assert Notification.objects.filter(type="internship_daily_log_missing").count() == 1


@pytest.mark.django_db
def test_increased_missing_set_sends_new_reminder_and_supersedes_previous():
    assignment = _mk_assignment(
        final_start=date(2025, 10, 6),
        final_end=date(2025, 10, 8),
        schedule_days=[
            {"weekday": "mon", "expected_hours": Decimal("7.0"), "is_active": True},
            {"weekday": "tue", "expected_hours": Decimal("7.0"), "is_active": True},
            {"weekday": "wed", "expected_hours": Decimal("6.0"), "is_active": True},
        ],
    )

    first = process_missing_day_reminders_for_assignment(assignment, today=date(2025, 10, 7))
    second = process_missing_day_reminders_for_assignment(assignment, today=date(2025, 10, 9))

    assert first is not None
    assert second is not None
    first.refresh_from_db()
    assert first.status == InternshipDailyLogReminder.STATUS_SUPERSEDED
    assert second.status == InternshipDailyLogReminder.STATUS_SENT
    assert second.missing_count == 3
    assert Notification.objects.filter(type="internship_daily_log_missing").count() == 1
    assert Notification.objects.get(type="internship_daily_log_missing").message == "Tem 3 sumários diários de estágio em falta."


@pytest.mark.django_db
def test_changed_missing_dates_send_new_reminder():
    assignment = _mk_assignment(
        final_start=date(2025, 10, 6),
        final_end=date(2025, 10, 7),
        schedule_days=[
            {"weekday": "mon", "expected_hours": Decimal("7.0"), "is_active": True},
            {"weekday": "tue", "expected_hours": Decimal("7.0"), "is_active": True},
        ],
    )
    first = process_missing_day_reminders_for_assignment(assignment, today=date(2025, 10, 7))
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=date(2025, 10, 6),
        hours=7,
        activities_summary="Segunda",
        status=InternshipDailyLogEntry.STATUS_SUBMITTED,
    )

    second = process_missing_day_reminders_for_assignment(assignment, today=date(2025, 10, 8))

    assert first is not None
    assert second is not None
    assert first.missing_dates_snapshot == ["2025-10-06"]
    assert second.missing_dates_snapshot == ["2025-10-07"]
    assert Notification.objects.filter(type="internship_daily_log_missing").count() == 1


@pytest.mark.django_db
def test_management_command_processes_assignments_and_prints_summary():
    school_year = _mk_school_year()
    _missing = _mk_assignment(
        final_start=date(2025, 10, 6),
        final_end=date(2025, 10, 6),
        schedule_days=[{"weekday": "mon", "expected_hours": Decimal("7.0"), "is_active": True}],
        school_year=school_year,
    )
    assignment_ok = _mk_assignment(
        final_start=date(2025, 10, 6),
        final_end=date(2025, 10, 6),
        schedule_days=[{"weekday": "mon", "expected_hours": Decimal("7.0"), "is_active": True}],
        school_year=school_year,
    )
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment_ok.daily_log,
        assignment=assignment_ok,
        entry_date=date(2025, 10, 6),
        hours=7,
        activities_summary="Dia",
        status=InternshipDailyLogEntry.STATUS_SUBMITTED,
    )

    out = StringIO()
    call_command("send_missing_day_reminders", stdout=out)
    output = out.getvalue()

    assert "checked=2" in output
    assert "student_reminders_sent=1" in output
    assert "director_notifications_sent=0" in output
    assert "skipped_by_cadence=0" in output
    assert InternshipDailyLogReminder.objects.count() == 1


@pytest.mark.django_db
def test_student_summary_exposes_missing_dates_and_latest_reminder():
    today = date.today()
    weekday_codes = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    assignment = _mk_assignment(
        final_start=today - timedelta(days=1),
        final_end=today,
        schedule_days=[
            {"weekday": weekday_codes[(today - timedelta(days=1)).weekday()], "expected_hours": Decimal("7.0"), "is_active": True},
            {"weekday": weekday_codes[today.weekday()], "expected_hours": Decimal("6.0"), "is_active": True},
        ],
    )
    process_missing_day_reminders_for_assignment(assignment, today=today)

    client = APIClient()
    client.force_authenticate(user=assignment.enrollment.student_profile.user)
    response = client.get("/api/daily-logs/me/")

    assert response.status_code == status.HTTP_200_OK
    assert response.data["missing_expected_dates"] == [(today - timedelta(days=1)).isoformat()]
    assert response.data["latest_missing_day_reminder"]["missing_count"] == 1


@pytest.mark.django_db
def test_director_summary_includes_students_with_missing_days_count():
    assignment = _mk_assignment(
        final_start=date(2025, 10, 6),
        final_end=date(2025, 10, 6),
        schedule_days=[{"weekday": "mon", "expected_hours": Decimal("7.0"), "is_active": True}],
    )
    process_missing_day_reminders_for_assignment(assignment, today=date(2025, 10, 7))

    client = APIClient()
    client.force_authenticate(user=assignment.proposed_by)
    response = client.get("/api/director/daily-log-entries/summary/")

    assert response.status_code == status.HTTP_200_OK
    assert response.data["students_with_missing_days_count"] == 1
