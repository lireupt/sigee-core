from datetime import date, timedelta
from decimal import Decimal

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import (
    Internship,
    InternshipAssignment,
    InternshipDailyLog,
    InternshipDailyLogEntry,
    InternshipExpectedLogDay,
)
from internships.services.expected_days import (
    count_expected_days,
    count_expected_hours,
    generate_expected_days_for_assignment,
    get_expected_days_for_assignment,
)
from internships.utils.schedule import replace_internship_schedule_days
from tests.helpers.director_scope import assign_director_to_course, ensure_class_group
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


def _mk_course():
    return Course.objects.create(name="TIS", code=f"TIS-{Course.objects.count() + 1}")


def _mk_company(*, course, school_year, slug="expected"):
    user = User.objects.create_user(
        username=f"company_{slug}",
        email=f"{slug}@company.com",
        role="company",
        password="pass",
    )
    company = CompanyProfile.objects.create(
        user=user,
        nif=f"{830000000 + len(slug):09d}",
        legal_name=f"Empresa {slug}",
        company_email=f"{slug}@company.com",
        contact_name="Contact",
        contact_email="contact@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    CompanyCourseScope.objects.create(company=company, course=course, school_year=school_year, is_active=True)
    CompanySchoolYearActivation.objects.create(company=company, school_year=school_year, is_active=True)
    return user, company


def _mk_director(*, course, school_year, slug="expected"):
    user = User.objects.create_user(
        username=f"director_{slug}",
        email=f"{slug}@escola.example",
        role="director",
        password="pass",
    )
    assign_director_to_course(
        user,
        course,
        school_year=school_year,
        curricular_year=3,
        class_group_code="A",
        group_name=f"Grupo {slug}",
    )
    return user


def _mk_student(*, course, school_year, slug="expected"):
    student = User.objects.create_user(
        username=f"student_{slug}",
        email=f"{slug}@escola.example",
        role="student",
        password="pass",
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
    return student, enrollment


def _mk_assignment(*, final_start, final_end, status=InternshipAssignment.STATUS_ACCEPTED):
    school_year = _mk_school_year()
    course = _mk_course()
    _, company = _mk_company(course=course, school_year=school_year, slug=f"co-{User.objects.count()}")
    director = _mk_director(course=course, school_year=school_year, slug=f"dir-{User.objects.count()}")
    _, enrollment = _mk_student(course=course, school_year=school_year, slug=f"stu-{User.objects.count()}")
    internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        title="Estágio esperado",
        description="Desc",
        location="Cidade Exemplo",
        slots=1,
        status=Internship.STATUS_APPROVED,
        final_start_date=final_start,
        final_end_date=final_end,
        final_weekdays=["mon", "wed"],
        final_time_start="09:00",
        final_time_end="17:00",
        final_break_minutes=60,
        final_total_minutes=420,
        required_total_minutes=1500,
    )
    replace_internship_schedule_days(
        internship,
        "final",
        [
            {"weekday": "mon", "expected_hours": Decimal("7.0"), "is_active": True},
            {"weekday": "wed", "expected_hours": Decimal("5.5"), "is_active": True},
            {"weekday": "fri", "expected_hours": Decimal("4.0"), "is_active": False},
        ],
    )
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=status,
    )
    return assignment


def _mk_proposed_assignment_for_daily_log(*, final_start, final_end, weekdays, slug):
    school_year = _mk_school_year()
    course = _mk_course()
    _, company = _mk_company(course=course, school_year=school_year, slug=f"co-{slug}")
    director = _mk_director(course=course, school_year=school_year, slug=f"dir-{slug}")
    student, enrollment = _mk_student(course=course, school_year=school_year, slug=f"stu-{slug}")
    internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        title=f"Estágio {slug}",
        description="Desc",
        location="Cidade Exemplo",
        slots=1,
        status=Internship.STATUS_APPROVED,
        start_date=final_start,
        end_date=final_end,
        final_start_date=final_start,
        final_end_date=final_end,
        final_weekdays=weekdays,
        final_time_start="09:00",
        final_time_end="17:00",
        final_break_minutes=60,
        final_total_minutes=420,
        required_total_minutes=420,
    )
    replace_internship_schedule_days(
        internship,
        "final",
        [{"weekday": weekday, "expected_hours": Decimal("7.0"), "is_active": True} for weekday in weekdays],
    )
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_PROPOSED,
    )
    return assignment, student


@pytest.mark.django_db
def test_generates_correct_number_of_days_and_expected_hours_for_weekly_pattern():
    assignment = _mk_assignment(final_start=date(2025, 10, 6), final_end=date(2025, 10, 19))

    rows = list(get_expected_days_for_assignment(assignment))

    assert [row.expected_date.isoformat() for row in rows] == [
        "2025-10-06",
        "2025-10-08",
        "2025-10-13",
        "2025-10-15",
    ]
    assert [float(row.expected_hours) for row in rows] == [7.0, 5.5, 7.0, 5.5]
    assert [row.source_weekday for row in rows] == ["mon", "wed", "mon", "wed"]
    assert count_expected_days(assignment) == 4
    assert count_expected_hours(assignment) == Decimal("25.00")


@pytest.mark.django_db
def test_generation_respects_midweek_start_and_end_bounds():
    assignment = _mk_assignment(final_start=date(2025, 10, 8), final_end=date(2025, 10, 15))

    rows = list(get_expected_days_for_assignment(assignment))

    assert [row.expected_date.isoformat() for row in rows] == ["2025-10-08", "2025-10-13", "2025-10-15"]


@pytest.mark.django_db
def test_generation_is_idempotent():
    assignment = _mk_assignment(final_start=date(2025, 10, 6), final_end=date(2025, 10, 19))

    first_count = count_expected_days(assignment)
    generate_expected_days_for_assignment(assignment)
    second_count = count_expected_days(assignment)

    assert first_count == 4
    assert second_count == 4
    assert InternshipExpectedLogDay.objects.filter(assignment=assignment).count() == 4


@pytest.mark.django_db
def test_accepting_assignment_generates_expected_log_days_for_today():
    today = date.today()
    weekday = today.strftime("%a").lower()[:3]
    assignment, student = _mk_proposed_assignment_for_daily_log(
        final_start=today,
        final_end=today,
        weekdays=[weekday],
        slug="accept-today",
    )

    client = APIClient()
    client.force_authenticate(user=student)
    response = client.post(f"/api/assignments/{assignment.id}/accept/", {}, format="json")

    assert response.status_code == status.HTTP_200_OK
    rows = list(InternshipExpectedLogDay.objects.filter(assignment=assignment))
    assert len(rows) == 1
    assert rows[0].expected_date == today

    daily_log_response = client.get("/api/daily-logs/me/")
    assert daily_log_response.status_code == status.HTTP_200_OK
    today_rows = [item for item in daily_log_response.data["expected_days"] if item["is_today"]]
    assert [item["expected_date"] for item in today_rows] == [today.isoformat()]


@pytest.mark.django_db
def test_accepting_assignment_with_past_start_does_not_apply_regularization_window():
    """A aceitação normal de uma atribuição cujo início já passou gera os dias
    esperados (incluindo os passados) mas NÃO aplica a janela de regularização
    retroativa automática. Essa janela só existe na correção retroativa
    explícita do planeamento final (``finalize_schedule`` com
    ``retroactive_correction=true``)."""

    today = date.today()
    weekdays = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    assignment, student = _mk_proposed_assignment_for_daily_log(
        final_start=today - timedelta(days=2),
        final_end=today,
        weekdays=weekdays,
        slug="accept-retro",
    )

    client = APIClient()
    client.force_authenticate(user=student)
    response = client.post(f"/api/assignments/{assignment.id}/accept/", {}, format="json")

    assert response.status_code == status.HTTP_200_OK
    rows = list(InternshipExpectedLogDay.objects.filter(assignment=assignment).order_by("expected_date"))
    assert [row.expected_date for row in rows] == [
        today - timedelta(days=2),
        today - timedelta(days=1),
        today,
    ]
    retroactive_rows = [row for row in rows if row.expected_date < today]
    assert retroactive_rows
    assert not any(row.created_by_retroactive_planning for row in retroactive_rows)
    assert all(row.retroactive_regularization_until is None for row in retroactive_rows)
    assert all(row.retroactive_planning_reason == "" for row in retroactive_rows)

    daily_log_response = client.get("/api/daily-logs/me/")
    assert daily_log_response.status_code == status.HTTP_200_OK
    expected_dates = [item["expected_date"] for item in daily_log_response.data["expected_days"]]
    assert (today - timedelta(days=2)).isoformat() in expected_dates
    assert today.isoformat() in expected_dates


@pytest.mark.django_db
def test_acceptance_expected_day_generation_is_idempotent():
    today = date.today()
    weekdays = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    assignment, student = _mk_proposed_assignment_for_daily_log(
        final_start=today - timedelta(days=1),
        final_end=today,
        weekdays=weekdays,
        slug="accept-idempotent",
    )

    client = APIClient()
    client.force_authenticate(user=student)
    response = client.post(f"/api/assignments/{assignment.id}/accept/", {}, format="json")
    assert response.status_code == status.HTTP_200_OK

    first_count = InternshipExpectedLogDay.objects.filter(assignment=assignment).count()
    generate_expected_days_for_assignment(assignment, refresh=True)
    second_count = InternshipExpectedLogDay.objects.filter(assignment=assignment).count()

    assert first_count == 2
    assert second_count == 2


@pytest.mark.django_db
def test_generation_falls_back_to_legacy_final_fields_when_no_child_rows_exist():
    school_year = _mk_school_year()
    course = _mk_course()
    _, company = _mk_company(course=course, school_year=school_year, slug="legacy-final")
    director = _mk_director(course=course, school_year=school_year, slug="legacy-final")
    _, enrollment = _mk_student(course=course, school_year=school_year, slug="legacy-final")
    internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        title="Fallback final",
        description="Desc",
        location="Cidade Exemplo",
        slots=1,
        status=Internship.STATUS_APPROVED,
        final_start_date=date(2025, 10, 6),
        final_end_date=date(2025, 10, 12),
        final_weekdays=["fri", "mon"],
        final_time_start="10:00",
        final_time_end="16:00",
        final_break_minutes=0,
        final_total_minutes=360,
        required_total_minutes=720,
    )
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )

    rows = list(get_expected_days_for_assignment(assignment))

    assert [row.expected_date.isoformat() for row in rows] == ["2025-10-06", "2025-10-10"]
    assert [float(row.expected_hours) for row in rows] == [6.0, 6.0]


@pytest.mark.django_db
def test_generated_expected_days_link_to_daily_log_if_it_exists():
    assignment = _mk_assignment(final_start=date(2025, 10, 6), final_end=date(2025, 10, 12))

    daily_log = InternshipDailyLog.objects.get(assignment=assignment)
    rows = list(get_expected_days_for_assignment(assignment))

    assert rows
    assert all(row.daily_log_id == daily_log.id for row in rows)
    assert all(row.entry_id is None for row in rows)
    assert all(row.status == InternshipExpectedLogDay.STATUS_PENDING for row in rows)


@pytest.mark.django_db
def test_finalize_schedule_generates_expected_days_for_existing_accepted_assignment():
    school_year = _mk_school_year()
    course = _mk_course()
    _, company = _mk_company(course=course, school_year=school_year, slug="hook-finalize")
    director = _mk_director(course=course, school_year=school_year, slug="hook-finalize")
    _, enrollment = _mk_student(course=course, school_year=school_year, slug="hook-finalize")
    internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        title="Finalize hook",
        description="Desc",
        location="Cidade Exemplo",
        slots=1,
        status=Internship.STATUS_APPROVED,
    )
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    InternshipExpectedLogDay.objects.filter(assignment=assignment).delete()

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.post(
        f"/api/internships/{internship.id}/finalize_schedule/",
        {
            "required_total_minutes": 840,
            "final_start_date": "2025-10-06",
            "final_end_date": "2025-10-12",
            "final_time_start": "09:00",
            "final_time_end": "17:00",
            "final_break_minutes": 60,
            "final_total_minutes": 420,
            "final_days": [
                {"weekday": "mon", "expected_hours": 7, "is_active": True},
                {"weekday": "wed", "expected_hours": 5, "is_active": True},
            ],
        },
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    assert InternshipExpectedLogDay.objects.filter(assignment=assignment).count() == 2


@pytest.mark.django_db
def test_generation_does_nothing_without_final_schedule():
    school_year = _mk_school_year()
    course = _mk_course()
    _, company = _mk_company(course=course, school_year=school_year, slug="no-final")
    director = _mk_director(course=course, school_year=school_year, slug="no-final")
    _, enrollment = _mk_student(course=course, school_year=school_year, slug="no-final")
    internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        title="No final",
        description="Desc",
        location="Cidade Exemplo",
        slots=1,
        status=Internship.STATUS_APPROVED,
    )
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )

    InternshipExpectedLogDay.objects.filter(assignment=assignment).delete()
    result = generate_expected_days_for_assignment(assignment)

    assert result == []
    assert InternshipExpectedLogDay.objects.filter(assignment=assignment).count() == 0


@pytest.mark.django_db
def test_finalize_schedule_refreshes_expected_days_when_execution_has_not_started():
    assignment = _mk_assignment(final_start=date(2025, 10, 6), final_end=date(2025, 10, 19))
    internship = assignment.internship
    director = assignment.proposed_by

    before_dates = list(
        InternshipExpectedLogDay.objects.filter(assignment=assignment).order_by("expected_date").values_list("expected_date", flat=True)
    )
    assert before_dates == [
        date(2025, 10, 6),
        date(2025, 10, 8),
        date(2025, 10, 13),
        date(2025, 10, 15),
    ]

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.post(
        f"/api/internships/{internship.id}/finalize_schedule/",
        {
            "required_total_minutes": 720,
            "final_start_date": "2025-10-06",
            "final_end_date": "2025-10-19",
            "final_time_start": "09:00",
            "final_time_end": "17:00",
            "final_break_minutes": 60,
            "final_total_minutes": 420,
            "final_days": [
                {"weekday": "tue", "expected_hours": 7, "is_active": True},
                {"weekday": "thu", "expected_hours": 7, "is_active": True},
            ],
        },
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    after_dates = list(
        InternshipExpectedLogDay.objects.filter(assignment=assignment).order_by("expected_date").values_list("expected_date", flat=True)
    )
    assert after_dates == [
        date(2025, 10, 7),
        date(2025, 10, 9),
        date(2025, 10, 14),
        date(2025, 10, 16),
    ]


@pytest.mark.django_db
def test_finalize_schedule_rejects_unsafe_refresh_after_real_daily_log_execution():
    assignment = _mk_assignment(final_start=date(2025, 10, 6), final_end=date(2025, 10, 19))
    internship = assignment.internship
    director = assignment.proposed_by

    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=date(2025, 10, 6),
        hours=7,
        activities_summary="Execução real",
        observations_by_student="Observação",
        status=InternshipDailyLogEntry.STATUS_DRAFT,
    )

    before_dates = list(
        InternshipExpectedLogDay.objects.filter(assignment=assignment).order_by("expected_date").values_list("expected_date", flat=True)
    )

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.post(
        f"/api/internships/{internship.id}/finalize_schedule/",
        {
            "required_total_minutes": 720,
            "final_start_date": "2025-10-06",
            "final_end_date": "2025-10-19",
            "final_time_start": "09:00",
            "final_time_end": "17:00",
            "final_break_minutes": 60,
            "final_total_minutes": 420,
            "final_days": [
                {"weekday": "tue", "expected_hours": 7, "is_active": True},
                {"weekday": "thu", "expected_hours": 7, "is_active": True},
            ],
        },
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert (
        response.data["error"]["detail"]
        == "Já existem registos diários neste estágio. Não é possível alterar automaticamente o planeamento final nesta fase."
    )
    after_dates = list(
        InternshipExpectedLogDay.objects.filter(assignment=assignment).order_by("expected_date").values_list("expected_date", flat=True)
    )
    assert after_dates == before_dates
