"""Phase 1 — integration tests for the Company Tutor groundwork in internships.

Validates that:
- ``InternshipAssignment`` accepts NULL ``company_tutor`` and
  ``company_location`` (i.e. behavior for legacy data is unchanged);
- ``InternshipAssignment.company_tutor`` can be set to a real tutor user;
- ``assignment_operational_actor`` returns the company user when no tutor
  is attached, and the tutor when one is attached;
- ``InternshipViewSet.duplicate``/``restore`` continue to bypass any
  identity except the institutional company account — a tutor identity is
  rejected, exercising the defense-in-depth hardening from Phase 1.
"""

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from core.policies import assignment_operational_actor
from internships.models import Internship, InternshipAssignment
from users.models import (
    CompanyLocation,
    CompanyProfile,
    CompanySchoolYearActivation,
    CompanyTutor,
    Course,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    User,
)


def _mk_school_year():
    return SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )


def _mk_course(code="TIS"):
    return Course.objects.create(name=f"Curso {code}", code=code)


def _mk_company(course, *, suffix="alpha", uses_tutors=False):
    company_user = User.objects.create_user(
        username=f"company_{suffix}",
        email=f"{suffix}@company.test",
        role="company",
        password="pass",
    )
    return CompanyProfile.objects.create(
        user=company_user,
        nif=f"6{abs(hash(suffix)) % 10**8:08d}"[:9],
        legal_name=f"Empresa {suffix}",
        company_email=f"{suffix}@company.test",
        contact_name="Contact",
        contact_email="contact@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
        uses_tutors=uses_tutors,
    )


def _mk_internship(course, company, status_value=Internship.STATUS_DRAFT):
    return Internship.objects.create(
        company=company,
        course=course,
        title=f"Estágio {course.code}",
        description="Desc",
        slots=1,
        location="Cidade Exemplo",
        status=status_value,
        start_date=timezone.now().date(),
        end_date=timezone.now().date() + timedelta(days=30),
    )


def _mk_student(suffix, course, school_year):
    user = User.objects.create_user(
        username=f"student_{suffix}",
        email=f"a{suffix}@escola.example",
        role="student",
        password="pass",
    )
    profile = StudentProfile.objects.create(user=user, course=course)
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=school_year,
        course=course,
        class_group="A",
        curricular_year=2,
    )
    return user, profile, enrollment


def _mk_tutor(company, *, suffix="t1"):
    user = User.objects.create_user(
        username=f"tutor_{suffix}",
        email=f"tutor_{suffix}@company.test",
        role="company_tutor",
        password="pass",
    )
    tutor_record = CompanyTutor.objects.create(user=user, company=company)
    return user, tutor_record


def _mk_assignment(internship, enrollment, **extra):
    return InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_PROPOSED,
        **extra,
    )


# ----------------------------
# Schema acceptance / nullable groundwork
# ----------------------------

@pytest.mark.django_db
def test_assignment_accepts_null_tutor_and_location():
    year = _mk_school_year()
    course = _mk_course("AS1")
    company = _mk_company(course, suffix="nullt")
    internship = _mk_internship(course, company)
    _, _, enrollment = _mk_student("nullt", course, year)

    assignment = _mk_assignment(internship, enrollment)
    assignment.refresh_from_db()
    assert assignment.company_tutor_id is None
    assert assignment.company_location_id is None


@pytest.mark.django_db
def test_assignment_accepts_tutor_and_location_when_set():
    year = _mk_school_year()
    course = _mk_course("AS2")
    company = _mk_company(course, suffix="withtut")
    internship = _mk_internship(course, company)
    _, _, enrollment = _mk_student("withtut", course, year)

    tutor_user, _ = _mk_tutor(company, suffix="alpha")
    location = CompanyLocation.objects.create(company=company, name="Localidade Exemplo")
    assignment = _mk_assignment(
        internship,
        enrollment,
        company_tutor=tutor_user,
        company_location=location,
    )
    assignment.refresh_from_db()
    assert assignment.company_tutor_id == tutor_user.id
    assert assignment.company_location_id == location.id


# ----------------------------
# assignment_operational_actor
# ----------------------------

@pytest.mark.django_db
def test_assignment_operational_actor_returns_company_user_without_tutor():
    year = _mk_school_year()
    course = _mk_course("AOA1")
    company = _mk_company(course, suffix="noact")
    internship = _mk_internship(course, company)
    _, _, enrollment = _mk_student("noact", course, year)
    assignment = _mk_assignment(internship, enrollment)

    assert assignment_operational_actor(assignment) == company.user


@pytest.mark.django_db
def test_assignment_operational_actor_returns_tutor_when_present():
    year = _mk_school_year()
    course = _mk_course("AOA2")
    company = _mk_company(course, suffix="tutact", uses_tutors=True)
    internship = _mk_internship(course, company)
    _, _, enrollment = _mk_student("tutact", course, year)

    tutor_user, _ = _mk_tutor(company, suffix="beta")
    assignment = _mk_assignment(internship, enrollment, company_tutor=tutor_user)
    assert assignment_operational_actor(assignment) == tutor_user


# ----------------------------
# Hardening: duplicate/restore must reject non-institutional identities
# ----------------------------

def _internships_url(pk: str, action: str) -> str:
    return f"/api/internships/{pk}/{action}/"


@pytest.mark.django_db
def test_tutor_cannot_duplicate_internship():
    course = _mk_course("DUP1")
    company = _mk_company(course, suffix="dup1")
    internship = _mk_internship(course, company, status_value=Internship.STATUS_DRAFT)
    tutor_user, _ = _mk_tutor(company, suffix="duptut")

    client = APIClient()
    client.force_authenticate(user=tutor_user)
    response = client.post(_internships_url(internship.pk, "duplicate"))
    assert response.status_code == status.HTTP_403_FORBIDDEN
    # Sanity: no new internship was created.
    assert Internship.objects.filter(company=company).count() == 1


@pytest.mark.django_db
def test_tutor_cannot_restore_internship():
    course = _mk_course("RST1")
    company = _mk_company(course, suffix="rst1")
    internship = _mk_internship(course, company, status_value=Internship.STATUS_DRAFT)
    internship.archived_at = timezone.now()
    internship.save(update_fields=["archived_at"])
    tutor_user, _ = _mk_tutor(company, suffix="rsttut")

    client = APIClient()
    client.force_authenticate(user=tutor_user)
    response = client.post(_internships_url(internship.pk, "restore"))
    assert response.status_code == status.HTTP_403_FORBIDDEN
    internship.refresh_from_db()
    assert internship.archived_at is not None


@pytest.mark.django_db
def test_company_owner_can_still_duplicate_internship():
    """Regression: the hardening must not break the legitimate path."""
    year = _mk_school_year()
    course = _mk_course("DUPOK")
    company = _mk_company(course, suffix="dupok")
    # Company must be operationally activated for the active school year so
    # the IsOperationallyActiveCompany guard passes.
    CompanySchoolYearActivation.objects.create(
        company=company,
        school_year=year,
        is_active=True,
        activated_at=timezone.now(),
    )
    internship = _mk_internship(course, company, status_value=Internship.STATUS_DRAFT)

    client = APIClient()
    client.force_authenticate(user=company.user)
    response = client.post(_internships_url(internship.pk, "duplicate"))
    assert response.status_code == status.HTTP_201_CREATED
    assert Internship.objects.filter(company=company).count() == 2
