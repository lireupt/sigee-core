"""Phase 2 — API tests for the ``uses_tutors`` settings endpoint."""

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import Internship, InternshipAssignment
from users.models import (
    CompanyProfile,
    CompanyTutor,
    Course,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    User,
)


SETTINGS_URL = "/api/company/settings/current/"


def _make_company(*, suffix: str = "alpha") -> CompanyProfile:
    user = User.objects.create_user(
        username=f"company_{suffix}",
        email=f"{suffix}@company.test",
        role="company",
        password="pass",
    )
    return CompanyProfile.objects.create(
        user=user,
        nif=f"9{abs(hash(suffix)) % 10**8:08d}"[:9],
        legal_name=f"Empresa {suffix}",
        company_email=f"{suffix}@company.test",
        contact_name="C",
        contact_email="c@c.test",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )


def _make_tutor(company, *, suffix="t1"):
    user = User.objects.create_user(
        username=f"tutor_{suffix}",
        email=f"tutor_{suffix}@company.test",
        role="company_tutor",
        password="pass",
    )
    return user, CompanyTutor.objects.create(user=user, company=company)


def _make_internship(company, course):
    return Internship.objects.create(
        company=company,
        course=course,
        title="X",
        description="D",
        slots=1,
        location="L",
        status=Internship.STATUS_APPROVED,
        start_date=timezone.now().date(),
        end_date=timezone.now().date() + timedelta(days=30),
    )


def _make_student_enrollment(course, school_year, *, suffix="s1"):
    user = User.objects.create_user(
        username=f"stud_{suffix}",
        email=f"a{suffix}@escola.example",
        role="student",
        password="pass",
    )
    profile = StudentProfile.objects.create(user=user, course=course)
    return StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=school_year,
        course=course,
        class_group="A",
        curricular_year=2,
    )


@pytest.mark.django_db
def test_company_reads_settings_with_default_false():
    company = _make_company(suffix="readset")
    client = APIClient()
    client.force_authenticate(user=company.user)
    response = client.get(SETTINGS_URL)
    assert response.status_code == status.HTTP_200_OK
    assert response.json() == {"uses_tutors": False}


@pytest.mark.django_db
def test_company_enables_uses_tutors():
    company = _make_company(suffix="enable")
    client = APIClient()
    client.force_authenticate(user=company.user)
    response = client.patch(SETTINGS_URL, {"uses_tutors": True}, format="json")
    assert response.status_code == status.HTTP_200_OK
    assert response.json()["uses_tutors"] is True
    company.refresh_from_db()
    assert company.uses_tutors is True


@pytest.mark.django_db
def test_company_disables_uses_tutors_without_active_tutor_assignments():
    company = _make_company(suffix="disable")
    company.uses_tutors = True
    company.save(update_fields=["uses_tutors"])
    client = APIClient()
    client.force_authenticate(user=company.user)
    response = client.patch(SETTINGS_URL, {"uses_tutors": False}, format="json")
    assert response.status_code == status.HTTP_200_OK
    company.refresh_from_db()
    assert company.uses_tutors is False


@pytest.mark.django_db
def test_company_cannot_disable_uses_tutors_with_active_assignments_having_tutor():
    SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="C", code="SET1")
    company = _make_company(suffix="block")
    company.uses_tutors = True
    company.save(update_fields=["uses_tutors"])
    internship = _make_internship(company, course)
    tutor_user, _ = _make_tutor(company, suffix="block")
    enrollment = _make_student_enrollment(course, SchoolYear.objects.get(code="2025/2026"), suffix="block")
    InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_ACCEPTED,
        company_tutor=tutor_user,
    )

    client = APIClient()
    client.force_authenticate(user=company.user)
    response = client.patch(SETTINGS_URL, {"uses_tutors": False}, format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    error = response.json()["error"]
    assert error["detail"] == (
        "Não é possível desativar o modo tutor enquanto existirem "
        "tutores atribuídos a estágios ativos."
    )
    assert error["fields"]["active_assignments_with_tutor"] == ["1"]
    company.refresh_from_db()
    assert company.uses_tutors is True


@pytest.mark.django_db
def test_tutor_cannot_access_settings_endpoint():
    company = _make_company(suffix="tblock")
    tutor_user, _ = _make_tutor(company, suffix="tblock")
    client = APIClient()
    client.force_authenticate(user=tutor_user)
    assert client.get(SETTINGS_URL).status_code == status.HTTP_403_FORBIDDEN
    response = client.patch(SETTINGS_URL, {"uses_tutors": True}, format="json")
    assert response.status_code == status.HTTP_403_FORBIDDEN
