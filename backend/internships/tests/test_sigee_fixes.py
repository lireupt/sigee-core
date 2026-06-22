"""Tests for 4 critical SIGEE fixes.

P1 — expected_end_date in DailyLogMeSerializer and DirectorAssignmentOperationalDetailSerializer.
P4 — DirectorExpectedDayExceptionSerializer now includes student_note and reason_code.
"""

from datetime import date, timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from internships.models import (
    Internship,
    InternshipAssignment,
    InternshipDailyLog,
    InternshipExpectedDayException,
    InternshipExpectedLogDay,
)
from internships.services.planning import compute_remaining_projected_end_date
from tests.helpers.director_scope import assign_director_to_course, ensure_class_group
from users.models import (
    CompanyProfile,
    CompanyTutor,
    Course,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    User,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _school_year():
    return SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )


def _course():
    return Course.objects.create(name="TIS", code="TIS")


def _director(course, school_year):
    user = User.objects.create_user(
        username="dir_fix",
        email="director.fix@school.test",
        role="director",
        password="pass",
    )
    assign_director_to_course(user, course, school_year=school_year, curricular_year=2, class_group_code="A")
    return user


def _company(course):
    user = User.objects.create_user(
        username="co_fix",
        email="fix@company.test",
        role="company",
        password="pass",
    )
    return CompanyProfile.objects.create(
        user=user,
        nif="500000001",
        legal_name="Empresa Fix",
        company_email="fix@company.test",
        status=CompanyProfile.STATUS_APPROVED,
    )


def _build_assignment(course, company, school_year, director):
    today = timezone.localdate()
    internship = Internship.objects.create(
        company=company,
        course=course,
        title="Estágio Teste Fix",
        description="D",
        slots=1,
        location="Local",
        status=Internship.STATUS_ACTIVE,
        start_date=today - timedelta(days=20),
        end_date=today + timedelta(days=60),
        final_start_date=today - timedelta(days=20),
        required_total_minutes=300 * 60,  # 300 h
        final_total_minutes=6 * 60,       # 6 h/day
        final_weekdays=["mon", "tue", "wed", "thu", "fri"],
        final_time_start="09:00",
        final_time_end="15:00",
    )
    student_user = User.objects.create_user(
        username="stud_fix",
        email="a12345@escola.example",
        role="student",
        password="pass",
    )
    profile = StudentProfile.objects.create(user=student_user, course=course)
    cg = ensure_class_group(course, school_year=school_year, curricular_year=2, code="A")
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=school_year,
        course=course,
        class_group="A",
        class_group_ref=cg,
        curricular_year=2,
    )
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    return assignment, internship, student_user


def _auth_client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


# ---------------------------------------------------------------------------
# P1 — compute_remaining_projected_end_date unit tests
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_remaining_projected_end_date_returns_future_date():
    year = _school_year()
    course = _course()
    director = _director(course, year)
    company = _company(course)
    assignment, internship, _ = _build_assignment(course, company, year, director)

    result = compute_remaining_projected_end_date(internship=internship, approved_minutes=0)
    assert result is not None
    assert result > date.today()


@pytest.mark.django_db
def test_remaining_projected_end_date_returns_none_when_complete():
    year = _school_year()
    course = _course()
    director = _director(course, year)
    company = _company(course)
    _, internship, _ = _build_assignment(course, company, year, director)

    result = compute_remaining_projected_end_date(
        internship=internship,
        approved_minutes=internship.required_total_minutes,
    )
    assert result is None


@pytest.mark.django_db
def test_remaining_projected_end_date_none_without_schedule():
    year = _school_year()
    course = _course()
    director = _director(course, year)
    company = _company(course)

    today = timezone.localdate()
    internship = Internship.objects.create(
        company=company,
        course=course,
        title="Sem horário",
        description="D",
        slots=1,
        location="L",
        status=Internship.STATUS_ACTIVE,
        start_date=today - timedelta(days=5),
        end_date=today + timedelta(days=30),
        required_total_minutes=300 * 60,
    )
    result = compute_remaining_projected_end_date(internship=internship, approved_minutes=0)
    assert result is None


# ---------------------------------------------------------------------------
# P1 — DailyLogMeSerializer includes expected_end_date
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_student_daily_log_includes_expected_end_date():
    year = _school_year()
    course = _course()
    director = _director(course, year)
    company = _company(course)
    assignment, internship, student_user = _build_assignment(course, company, year, director)

    # Daily log may be auto-created by a signal on assignment save.
    InternshipDailyLog.objects.get_or_create(
        assignment=assignment,
        defaults={
            "student": student_user,
            "school_year": year,
            "total_required_hours": 300,
            "submitted_hours": 0,
            "approved_hours": 0,
        },
    )

    client = _auth_client(student_user)
    response = client.get("/api/daily-logs/me/")
    assert response.status_code == 200
    data = response.json()
    assert "assignment" in data
    assert "internship" in data["assignment"]
    assert "expected_end_date" in data["assignment"]["internship"]


# ---------------------------------------------------------------------------
# P4 — DirectorExpectedDayExceptionSerializer includes student_note and reason_code
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_director_exception_detail_includes_student_note_and_reason_code():
    year = _school_year()
    course = _course()
    director = _director(course, year)
    company = _company(course)
    assignment, internship, student_user = _build_assignment(course, company, year, director)

    today = timezone.localdate()
    expected_day = InternshipExpectedLogDay.objects.create(
        assignment=assignment,
        expected_date=today - timedelta(days=3),
        expected_hours=6,
        source_weekday="mon",
        source_type="planned",
        status="missing",
    )
    exception = InternshipExpectedDayException.objects.create(
        expected_day=expected_day,
        exception_type="absence",
        reason_code="medical",
        student_note="Fui ao médico.",
        status="pending",
        submitted_by=student_user,
    )

    client = _auth_client(director)
    response = client.get(
        f"/api/director/expected-day-exceptions/{exception.id}/",
        HTTP_X_ACTING_CONTEXT="director",
    )
    assert response.status_code == 200
    data = response.json()
    assert data.get("student_note") == "Fui ao médico."
    assert data.get("reason_code") == "medical"
    assert data.get("submitted_at") is not None
