from datetime import date, timedelta
from decimal import Decimal

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import (
    Internship,
    InternshipAssignment,
    InternshipDailyLogEntry,
    InternshipExpectedDayException,
    InternshipExpectedLogDay,
)
from internships.services.expected_day_reconciliation import (
    is_expected_day_missing,
    reconcile_expected_days_for_assignment,
)
from internships.utils.schedule import replace_internship_schedule_days
from users.models import (
    CompanyCourseScope,
    CompanyProfile,
    CompanySchoolYearActivation,
    Course,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    User,
)


def _mk_school_year():
    return SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )


def _mk_assignment(*, final_start=None, final_end=None, schedule_days=None):
    if final_start is None:
        final_start = date(2025, 10, 6)
    if final_end is None:
        final_end = date(2025, 10, 8)
    if schedule_days is None:
        schedule_days = [
            {"weekday": "mon", "expected_hours": Decimal("7.0"), "is_active": True},
            {"weekday": "tue", "expected_hours": Decimal("6.0"), "is_active": True},
            {"weekday": "wed", "expected_hours": Decimal("5.0"), "is_active": True},
        ]
    school_year = _mk_school_year()
    course = Course.objects.create(name="TIS", code=f"TIS-{User.objects.count() + 1}")

    company_user = User.objects.create_user(
        username=f"company_{User.objects.count()}",
        email=f"company_{User.objects.count()}@company.com",
        role="company",
        password="pass",
    )
    company = CompanyProfile.objects.create(
        user=company_user,
        nif=f"{840000000 + User.objects.count():09d}",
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
    group = OperationalGroup.objects.create(name=f"Grupo {User.objects.count()}", is_active=True)
    OperationalGroupMembership.objects.create(group=group, user=director, role_in_group=OperationalGroupMembership.ROLE_DIRECTOR)
    OperationalGroupCourse.objects.create(group=group, course=course)

    student = User.objects.create_user(
        username=f"student_{User.objects.count()}",
        email=f"student_{User.objects.count()}@escola.example",
        role="student",
        password="pass",
    )
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=school_year,
        course=course,
        class_group="A",
        curricular_year=3,
    )

    internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        title="Reconciliação",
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
        required_total_minutes=1080,
    )
    replace_internship_schedule_days(
        internship,
        "final",
        schedule_days,
    )
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    assignment.refresh_from_db()
    return assignment


@pytest.mark.django_db
def test_is_expected_day_missing_uses_next_day_cutoff():
    assert is_expected_day_missing(date(2025, 10, 6), date(2025, 10, 7)) is True
    assert is_expected_day_missing(date(2025, 10, 7), date(2025, 10, 7)) is False


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("entry_status", "expected_status"),
    [
        (InternshipDailyLogEntry.STATUS_DRAFT, InternshipExpectedLogDay.STATUS_PENDING),
        (InternshipDailyLogEntry.STATUS_SUBMITTED, InternshipExpectedLogDay.STATUS_SUBMITTED),
        (InternshipDailyLogEntry.STATUS_APPROVED, InternshipExpectedLogDay.STATUS_APPROVED),
        (InternshipDailyLogEntry.STATUS_NEEDS_CHANGES, InternshipExpectedLogDay.STATUS_SUBMITTED),
    ],
)
def test_reconciliation_maps_entry_statuses(entry_status, expected_status):
    assignment = _mk_assignment()
    daily_log = assignment.daily_log
    expected_day = assignment.expected_log_days.get(expected_date=date(2025, 10, 6))

    entry = InternshipDailyLogEntry.objects.create(
        daily_log=daily_log,
        assignment=assignment,
        entry_date=date(2025, 10, 6),
        hours=7,
        activities_summary="Dia",
        status=entry_status,
    )

    expected_day.refresh_from_db()
    assert expected_day.entry_id == entry.id
    assert expected_day.status == expected_status


@pytest.mark.django_db
def test_previous_day_without_entry_becomes_missing_but_same_day_stays_pending():
    assignment = _mk_assignment()
    reconcile_expected_days_for_assignment(assignment, today=date(2025, 10, 7))

    monday = assignment.expected_log_days.get(expected_date=date(2025, 10, 6))
    tuesday = assignment.expected_log_days.get(expected_date=date(2025, 10, 7))

    assert monday.status == InternshipExpectedLogDay.STATUS_MISSING
    assert tuesday.status == InternshipExpectedLogDay.STATUS_PENDING


@pytest.mark.django_db
def test_normal_acceptance_with_past_start_does_not_create_retroactive_window():
    """Aceitação normal de uma atribuição cujo início já passou não deve
    aplicar a janela de regularização retroativa automática: os dias esperados
    nascem sem ``retroactive_regularization_until`` nem
    ``created_by_retroactive_planning`` e a reconciliação normal marca os dias
    passados como MISSING (a janela só existe na correção retroativa explícita
    do planeamento final)."""

    assignment = _mk_assignment(final_start=date(2025, 10, 6), final_end=date(2025, 10, 8))

    for expected_day in assignment.expected_log_days.all():
        assert expected_day.retroactive_regularization_until is None
        assert expected_day.created_by_retroactive_planning is False
        assert expected_day.retroactive_planning_reason == ""

    reconcile_expected_days_for_assignment(assignment, today=date(2025, 10, 8))

    monday = assignment.expected_log_days.get(expected_date=date(2025, 10, 6))
    tuesday = assignment.expected_log_days.get(expected_date=date(2025, 10, 7))
    assert monday.status == InternshipExpectedLogDay.STATUS_MISSING
    assert tuesday.status == InternshipExpectedLogDay.STATUS_MISSING


@pytest.mark.django_db
def test_reconciliation_clears_missing_when_entry_is_created():
    assignment = _mk_assignment()
    reconcile_expected_days_for_assignment(assignment, today=date(2025, 10, 8))
    expected_day = assignment.expected_log_days.get(expected_date=date(2025, 10, 6))
    assert expected_day.status == InternshipExpectedLogDay.STATUS_MISSING

    entry = InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=date(2025, 10, 6),
        hours=7,
        activities_summary="Dia",
        status=InternshipDailyLogEntry.STATUS_SUBMITTED,
    )

    expected_day.refresh_from_db()
    assert expected_day.entry_id == entry.id
    assert expected_day.status == InternshipExpectedLogDay.STATUS_SUBMITTED


@pytest.mark.django_db
def test_reconciliation_is_idempotent():
    assignment = _mk_assignment()
    reconcile_expected_days_for_assignment(assignment, today=date(2025, 10, 8))
    first = list(assignment.expected_log_days.values_list("expected_date", "status", "entry_id"))
    reconcile_expected_days_for_assignment(assignment, today=date(2025, 10, 8))
    second = list(assignment.expected_log_days.values_list("expected_date", "status", "entry_id"))

    assert first == second


@pytest.mark.django_db
def test_approved_absence_exception_becomes_excused():
    assignment = _mk_assignment()
    expected_day = assignment.expected_log_days.get(expected_date=date(2025, 10, 6))
    InternshipExpectedDayException.objects.create(
        expected_day=expected_day,
        exception_type=InternshipExpectedDayException.TYPE_ABSENCE,
        reason_code=InternshipExpectedDayException.REASON_MEDICAL,
        status=InternshipExpectedDayException.STATUS_APPROVED,
        submitted_by=assignment.enrollment.student_profile.user,
    )

    reconcile_expected_days_for_assignment(assignment, today=date(2025, 10, 7))
    expected_day.refresh_from_db()

    assert expected_day.status == InternshipExpectedLogDay.STATUS_EXCUSED


@pytest.mark.django_db
def test_approved_non_required_exception_becomes_not_required():
    assignment = _mk_assignment()
    expected_day = assignment.expected_log_days.get(expected_date=date(2025, 10, 6))
    InternshipExpectedDayException.objects.create(
        expected_day=expected_day,
        exception_type=InternshipExpectedDayException.TYPE_NON_REQUIRED,
        reason_code=InternshipExpectedDayException.REASON_COMPANY,
        status=InternshipExpectedDayException.STATUS_APPROVED,
        submitted_by=assignment.enrollment.student_profile.user,
    )

    reconcile_expected_days_for_assignment(assignment, today=date(2025, 10, 7))
    expected_day.refresh_from_db()

    assert expected_day.status == InternshipExpectedLogDay.STATUS_NOT_REQUIRED


@pytest.mark.django_db
def test_pending_exception_is_ignored_by_reconciliation():
    assignment = _mk_assignment()
    expected_day = assignment.expected_log_days.get(expected_date=date(2025, 10, 6))
    InternshipExpectedDayException.objects.create(
        expected_day=expected_day,
        exception_type=InternshipExpectedDayException.TYPE_ABSENCE,
        reason_code=InternshipExpectedDayException.REASON_MEDICAL,
        status=InternshipExpectedDayException.STATUS_PENDING,
        submitted_by=assignment.enrollment.student_profile.user,
    )

    reconcile_expected_days_for_assignment(assignment, today=date(2025, 10, 7))
    expected_day.refresh_from_db()

    assert expected_day.status == InternshipExpectedLogDay.STATUS_MISSING


@pytest.mark.django_db
def test_rejected_exception_is_ignored_by_reconciliation():
    assignment = _mk_assignment()
    expected_day = assignment.expected_log_days.get(expected_date=date(2025, 10, 6))
    InternshipExpectedDayException.objects.create(
        expected_day=expected_day,
        exception_type=InternshipExpectedDayException.TYPE_NON_REQUIRED,
        reason_code=InternshipExpectedDayException.REASON_COMPANY,
        status=InternshipExpectedDayException.STATUS_REJECTED,
        submitted_by=assignment.enrollment.student_profile.user,
    )

    reconcile_expected_days_for_assignment(assignment, today=date(2025, 10, 7))
    expected_day.refresh_from_db()

    assert expected_day.status == InternshipExpectedLogDay.STATUS_MISSING


@pytest.mark.django_db
def test_approved_exception_overrides_daily_log_state():
    assignment = _mk_assignment()
    expected_day = assignment.expected_log_days.get(expected_date=date(2025, 10, 6))
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=date(2025, 10, 6),
        hours=7,
        activities_summary="Dia",
        status=InternshipDailyLogEntry.STATUS_APPROVED,
    )
    InternshipExpectedDayException.objects.create(
        expected_day=expected_day,
        exception_type=InternshipExpectedDayException.TYPE_ABSENCE,
        reason_code=InternshipExpectedDayException.REASON_MEDICAL,
        status=InternshipExpectedDayException.STATUS_APPROVED,
        submitted_by=assignment.enrollment.student_profile.user,
    )

    reconcile_expected_days_for_assignment(assignment, today=date(2025, 10, 7))
    expected_day.refresh_from_db()

    assert expected_day.entry_id is not None
    assert expected_day.status == InternshipExpectedLogDay.STATUS_EXCUSED


@pytest.mark.django_db
def test_delete_entry_triggers_reconciliation_and_clears_link():
    assignment = _mk_assignment()
    entry = InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=date(2025, 10, 6),
        hours=7,
        activities_summary="Dia",
        status=InternshipDailyLogEntry.STATUS_SUBMITTED,
    )
    expected_day = assignment.expected_log_days.get(expected_date=date(2025, 10, 6))
    assert expected_day.entry_id == entry.id

    entry.delete()

    expected_day.refresh_from_db()
    assert expected_day.entry_id is None
    assert expected_day.status == InternshipExpectedLogDay.STATUS_MISSING


@pytest.mark.django_db
def test_student_daily_log_summary_exposes_expected_day_counts():
    today = date.today()
    weekday_codes = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    schedule_days = [
        {"weekday": weekday_codes[(today - timedelta(days=1)).weekday()], "expected_hours": Decimal("7.0"), "is_active": True},
        {"weekday": weekday_codes[today.weekday()], "expected_hours": Decimal("6.0"), "is_active": True},
        {"weekday": weekday_codes[(today + timedelta(days=1)).weekday()], "expected_hours": Decimal("5.0"), "is_active": True},
    ]
    assignment = _mk_assignment(
        final_start=today - timedelta(days=1),
        final_end=today + timedelta(days=1),
        schedule_days=schedule_days,
    )
    student = assignment.enrollment.student_profile.user
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=today - timedelta(days=1),
        hours=7,
        activities_summary="Dia 1",
        status=InternshipDailyLogEntry.STATUS_SUBMITTED,
    )
    reconcile_expected_days_for_assignment(assignment, today=today)

    client = APIClient()
    client.force_authenticate(user=student)
    response = client.get("/api/daily-logs/me/")

    assert response.status_code == status.HTTP_200_OK
    assert response.data["expected_days_count"] == 3
    assert response.data["submitted_expected_days_count"] == 1
    assert response.data["approved_expected_days_count"] == 0
    assert response.data["missing_expected_days_count"] == 0


@pytest.mark.django_db
def test_director_summary_includes_missing_expected_day_count():
    assignment = _mk_assignment()
    director = assignment.proposed_by
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=date(2025, 10, 6),
        hours=7,
        activities_summary="Dia 1",
        status=InternshipDailyLogEntry.STATUS_SUBMITTED,
    )

    expected_day = assignment.expected_log_days.get(expected_date=date(2025, 10, 7))
    expected_day.status = InternshipExpectedLogDay.STATUS_MISSING
    expected_day.save(update_fields=["status"])

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.get("/api/director/daily-log-entries/summary/")

    assert response.status_code == status.HTTP_200_OK
    assert "missing_expected_days_count" in response.data
