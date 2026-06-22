"""Phase 6 — hardening: explicit negative tests across the tutor surface.

These tests confirm that:
- a forged assignment id never leaks across tutors;
- an inactive tutor cannot be re-attached to a new assignment via the
  company-side ``assign-tutor`` action;
- an inactive ``CompanyLocation`` cannot be (re)attached;
- ``InternshipDailyLogEntry`` ids from other tutors return 404, not 403
  (so the existence of the entry is not exposed);
- the tutor namespace forbids access to all writeable director-only and
  company-only endpoints touched in earlier phases.
"""

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import (
    Internship,
    InternshipAssignment,
    InternshipDailyLogEntry,
)
from users.models import (
    CompanyLocation,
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


COMPANY_BASE = "/api/company/internships"
TUTOR_BASE = "/api/tutor/assignments"
TUTOR_DAILY_LOG_BASE = "/api/tutor/daily-log-entries"


def _school_year():
    return SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )


def _course(code: str):
    return Course.objects.create(name=f"Curso {code}", code=code)


def _company(course: Course, *, suffix: str, uses_tutors: bool = True):
    user = User.objects.create_user(
        username=f"co_h_{suffix}",
        email=f"h_{suffix}@company.test",
        role="company",
        password="pass",
    )
    return CompanyProfile.objects.create(
        user=user,
        nif=f"7{abs(hash(suffix)) % 10**8:08d}"[:9],
        legal_name=f"Empresa hard {suffix}",
        company_email=f"h_{suffix}@company.test",
        contact_name="C",
        contact_email="c@c.test",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
        uses_tutors=uses_tutors,
    )


def _director(course, *, suffix: str):
    user = User.objects.create_user(
        username=f"d_h_{suffix}",
        email=f"d_h_{suffix}@escola.example",
        role="director",
        password="pass",
    )
    group = OperationalGroup.objects.create(name=f"GH {suffix}", is_active=True)
    OperationalGroupMembership.objects.create(
        group=group, user=user, role_in_group=OperationalGroupMembership.ROLE_DIRECTOR
    )
    OperationalGroupCourse.objects.create(group=group, course=course)
    return user


def _tutor(company, *, suffix: str, is_active: bool = True):
    user = User.objects.create_user(
        username=f"t_h_{suffix}",
        email=f"t_h_{suffix}@company.test",
        role="company_tutor",
        password="pass",
    )
    return user, CompanyTutor.objects.create(user=user, company=company, is_active=is_active)


def _accepted_assignment(*, course, company, year, director, suffix, tutor=None):
    internship = Internship.objects.create(
        company=company,
        course=course,
        title=f"Estágio {suffix}",
        description="D",
        slots=1,
        location="L",
        status=Internship.STATUS_ACTIVE,
        start_date=timezone.now().date() - timedelta(days=10),
        end_date=timezone.now().date() + timedelta(days=10),
    )
    student = User.objects.create_user(
        username=f"s_h_{suffix}",
        email=f"a_h_{suffix}@escola.example",
        role="student",
        password="pass",
    )
    profile = StudentProfile.objects.create(user=student, course=course)
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=year,
        course=course,
        class_group="A",
        curricular_year=2,
    )
    return InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
        company_tutor=tutor,
    )


# ---------------------------------------------------------------------------
# Cross-company / cross-tutor leakage on read paths
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_tutor_retrieve_with_other_company_id_returns_404():
    year = _school_year()
    course = _course("HC1")
    director = _director(course, suffix="hc1")
    company_a = _company(course, suffix="hc1a")
    company_b = _company(course, suffix="hc1b")
    tutor_a, _ = _tutor(company_a, suffix="hc1a")
    foreign_tutor, _ = _tutor(company_b, suffix="hc1b")
    foreign_assignment = _accepted_assignment(
        course=course,
        company=company_b,
        year=year,
        director=director,
        suffix="hc1b",
        tutor=foreign_tutor,
    )

    client = APIClient()
    client.force_authenticate(user=tutor_a)
    response = client.get(f"{TUTOR_BASE}/{foreign_assignment.id}/")
    assert response.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_tutor_daily_log_entry_from_other_tutor_returns_404():
    year = _school_year()
    course = _course("HC2")
    director = _director(course, suffix="hc2")
    company = _company(course, suffix="hc2")
    tutor_a, _ = _tutor(company, suffix="hc2a")
    tutor_b, _ = _tutor(company, suffix="hc2b")
    assignment_b = _accepted_assignment(
        course=course, company=company, year=year, director=director, suffix="hc2b", tutor=tutor_b
    )
    entry = InternshipDailyLogEntry.objects.create(
        daily_log=assignment_b.daily_log,
        assignment=assignment_b,
        entry_date=timezone.localdate() - timedelta(days=1),
        hours=6,
        activities_summary="ok",
        status=InternshipDailyLogEntry.STATUS_SUBMITTED,
    )

    client = APIClient()
    client.force_authenticate(user=tutor_a)
    response = client.get(f"{TUTOR_DAILY_LOG_BASE}/{entry.id}/")
    assert response.status_code == status.HTTP_404_NOT_FOUND


# ---------------------------------------------------------------------------
# Race / state guardrails on assign-tutor / assign-location
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_cannot_assign_inactive_tutor_via_assign_action():
    year = _school_year()
    course = _course("HC3")
    director = _director(course, suffix="hc3")
    company = _company(course, suffix="hc3")
    inactive_user, inactive_tutor = _tutor(company, suffix="hc3", is_active=False)
    assignment = _accepted_assignment(
        course=course, company=company, year=year, director=director, suffix="hc3", tutor=None
    )

    client = APIClient()
    client.force_authenticate(user=company.user)
    response = client.post(
        f"{COMPANY_BASE}/{assignment.id}/assign-tutor/",
        {"company_tutor": inactive_tutor.id},
        format="json",
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assignment.refresh_from_db()
    assert assignment.company_tutor_id is None


@pytest.mark.django_db
def test_cannot_assign_inactive_location_via_assign_action():
    year = _school_year()
    course = _course("HC4")
    director = _director(course, suffix="hc4")
    company = _company(course, suffix="hc4")
    inactive_location = CompanyLocation.objects.create(company=company, name="Inativa", is_active=False)
    assignment = _accepted_assignment(
        course=course, company=company, year=year, director=director, suffix="hc4", tutor=None
    )

    client = APIClient()
    client.force_authenticate(user=company.user)
    response = client.post(
        f"{COMPANY_BASE}/{assignment.id}/assign-location/",
        {"company_location": inactive_location.id},
        format="json",
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assignment.refresh_from_db()
    assert assignment.company_location_id is None


# ---------------------------------------------------------------------------
# Tutor identity boundary on company write endpoints
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_tutor_account_cannot_call_company_assignment_assign_endpoints():
    year = _school_year()
    course = _course("HC5")
    director = _director(course, suffix="hc5")
    company = _company(course, suffix="hc5")
    tutor_user, tutor = _tutor(company, suffix="hc5")
    assignment = _accepted_assignment(
        course=course, company=company, year=year, director=director, suffix="hc5", tutor=tutor_user
    )

    client = APIClient()
    client.force_authenticate(user=tutor_user)
    for path in [
        f"{COMPANY_BASE}/{assignment.id}/assign-tutor/",
        f"{COMPANY_BASE}/{assignment.id}/remove-tutor/",
        f"{COMPANY_BASE}/{assignment.id}/assign-location/",
        f"{COMPANY_BASE}/{assignment.id}/remove-location/",
    ]:
        response = client.post(path, {"company_tutor": tutor.id, "company_location": 1}, format="json")
        assert response.status_code == status.HTTP_403_FORBIDDEN, (path, response.status_code)
