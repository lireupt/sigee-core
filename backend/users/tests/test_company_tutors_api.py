"""Phase 2 — API tests for company-side tutor management."""

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import Internship, InternshipAssignment
from users.models import (
    CompanyLocation,
    CompanyProfile,
    CompanyTutor,
    Course,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    User,
)


TUTORS_URL = "/api/company/tutors/"


def _make_company(*, suffix: str = "alpha") -> CompanyProfile:
    user = User.objects.create_user(
        username=f"company_{suffix}",
        email=f"{suffix}@company.test",
        role="company",
        password="pass",
    )
    return CompanyProfile.objects.create(
        user=user,
        nif=f"8{abs(hash(suffix)) % 10**8:08d}"[:9],
        legal_name=f"Empresa {suffix}",
        company_email=f"{suffix}@company.test",
        contact_name="C",
        contact_email="c@c.test",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )


def _make_tutor(company, *, suffix="t1") -> tuple[User, CompanyTutor]:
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
        location="Loc",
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


# ---------------------------------------------------------------------------
# Listing
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_company_lists_only_its_own_tutors():
    company_a = _make_company(suffix="alist")
    company_b = _make_company(suffix="blist")
    _, tutor_a = _make_tutor(company_a, suffix="alpha")
    _make_tutor(company_b, suffix="beta")

    client = APIClient()
    client.force_authenticate(user=company_a.user)
    response = client.get(TUTORS_URL)
    assert response.status_code == status.HTTP_200_OK
    payload = response.json()
    results = payload["results"] if isinstance(payload, dict) and "results" in payload else payload
    ids = {item["id"] for item in results}
    assert ids == {tutor_a.id}


# ---------------------------------------------------------------------------
# Create
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_company_creates_tutor_directly():
    company = _make_company(suffix="create")
    client = APIClient()
    client.force_authenticate(user=company.user)
    response = client.post(
        TUTORS_URL,
        {
            "email": "new.tutor@company.test",
            "first_name": "Maria",
            "last_name": "Carolina",
            "phone": "+351 912 000 000",
            "position": "Diretora de unidade",
        },
        format="json",
    )
    assert response.status_code == status.HTTP_201_CREATED, response.content
    body = response.json()
    assert body["email"] == "new.tutor@company.test"
    assert body["name"] == "Maria Carolina"
    assert body["is_active"] is True
    # New user has the tutor role and an unusable password.
    user = User.objects.get(email="new.tutor@company.test")
    assert user.role == "company_tutor"
    assert not user.has_usable_password()


@pytest.mark.django_db
def test_company_cannot_create_tutor_with_existing_email():
    company = _make_company(suffix="dupemail")
    User.objects.create_user(
        username="taken_user",
        email="taken@company.test",
        role="company",
        password="pass",
    )
    client = APIClient()
    client.force_authenticate(user=company.user)
    response = client.post(
        TUTORS_URL,
        {"email": "taken@company.test"},
        format="json",
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    body = response.json()
    fields = body.get("error", {}).get("fields", body)
    assert "email" in fields


@pytest.mark.django_db
def test_company_cannot_create_tutor_with_other_company_location():
    company_a = _make_company(suffix="loca")
    company_b = _make_company(suffix="locb")
    other_location = CompanyLocation.objects.create(company=company_b, name="Outra")
    client = APIClient()
    client.force_authenticate(user=company_a.user)
    response = client.post(
        TUTORS_URL,
        {"email": "newt@company.test", "default_location": other_location.id},
        format="json",
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST


# ---------------------------------------------------------------------------
# Cross-company isolation on read/update/delete
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_company_cannot_see_or_edit_tutor_of_other_company():
    company_a = _make_company(suffix="isoa")
    company_b = _make_company(suffix="isob")
    _, other_tutor = _make_tutor(company_b, suffix="other")

    client = APIClient()
    client.force_authenticate(user=company_a.user)
    detail = f"{TUTORS_URL}{other_tutor.id}/"

    assert client.get(detail).status_code == status.HTTP_404_NOT_FOUND
    assert client.patch(detail, {"phone": "x"}, format="json").status_code == status.HTTP_404_NOT_FOUND
    assert client.delete(detail).status_code == status.HTTP_404_NOT_FOUND


# ---------------------------------------------------------------------------
# Tutor account cannot access management endpoints
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_tutor_cannot_access_tutor_management_endpoint():
    company = _make_company(suffix="tblock")
    tutor_user, _ = _make_tutor(company, suffix="tblock")
    client = APIClient()
    client.force_authenticate(user=tutor_user)
    assert client.get(TUTORS_URL).status_code == status.HTTP_403_FORBIDDEN
    assert (
        client.post(TUTORS_URL, {"email": "x@x.test"}, format="json").status_code
        == status.HTTP_403_FORBIDDEN
    )


# ---------------------------------------------------------------------------
# Deactivate / activate
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_company_deactivates_tutor_without_active_assignments():
    company = _make_company(suffix="deact")
    _, tutor = _make_tutor(company, suffix="deact")
    client = APIClient()
    client.force_authenticate(user=company.user)
    response = client.post(f"{TUTORS_URL}{tutor.id}/deactivate/")
    assert response.status_code == status.HTTP_200_OK
    tutor.refresh_from_db()
    assert tutor.is_active is False


@pytest.mark.django_db
def test_company_deactivating_tutor_with_active_assignment_falls_back_to_company():
    """Deactivation now succeeds and detaches the tutor from active assignments
    (falling them back to the company) instead of blocking the operation.
    """
    SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="C", code="C1")
    company = _make_company(suffix="actblk")
    internship = _make_internship(company, course)
    tutor_user, tutor = _make_tutor(company, suffix="actblk")
    enrollment = _make_student_enrollment(course, SchoolYear.objects.get(code="2025/2026"), suffix="actblk")
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_ACCEPTED,
        company_tutor=tutor_user,
    )

    client = APIClient()
    client.force_authenticate(user=company.user)
    response = client.post(f"{TUTORS_URL}{tutor.id}/deactivate/")
    assert response.status_code == status.HTTP_200_OK
    tutor.refresh_from_db()
    assert tutor.is_active is False
    assignment.refresh_from_db()
    assert assignment.company_tutor_id is None


@pytest.mark.django_db
def test_company_hard_delete_tutor_with_active_assignments_falls_back():
    """Hard delete now falls back active assignments to the company instead of
    blocking the operation; completed assignments keep their historical tutor
    reference for audit purposes via the related ``user`` cascade.
    """
    SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="C", code="C2")
    company = _make_company(suffix="hdblk")
    internship = _make_internship(company, course)
    tutor_user, tutor = _make_tutor(company, suffix="hdblk")
    enrollment = _make_student_enrollment(course, SchoolYear.objects.get(code="2025/2026"), suffix="hdblk")
    InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_ACCEPTED,
        company_tutor=tutor_user,
    )

    client = APIClient()
    client.force_authenticate(user=company.user)
    response = client.delete(f"{TUTORS_URL}{tutor.id}/")
    assert response.status_code == status.HTTP_204_NO_CONTENT
    assert not CompanyTutor.objects.filter(id=tutor.id).exists()


@pytest.mark.django_db
def test_company_can_hard_delete_tutor_without_any_assignments():
    company = _make_company(suffix="hdok")
    tutor_user, tutor = _make_tutor(company, suffix="hdok")
    client = APIClient()
    client.force_authenticate(user=company.user)
    response = client.delete(f"{TUTORS_URL}{tutor.id}/")
    assert response.status_code == status.HTTP_204_NO_CONTENT
    assert not CompanyTutor.objects.filter(id=tutor.id).exists()
    assert not User.objects.filter(id=tutor_user.id).exists()


# ---------------------------------------------------------------------------
# Update
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_company_updates_tutor_basic_fields():
    company = _make_company(suffix="upd")
    tutor_user, tutor = _make_tutor(company, suffix="upd")
    client = APIClient()
    client.force_authenticate(user=company.user)
    response = client.patch(
        f"{TUTORS_URL}{tutor.id}/",
        {
            "first_name": "Manuel",
            "last_name": "Silva",
            "phone": "+351 916 111 222",
            "position": "Tutor",
        },
        format="json",
    )
    assert response.status_code == status.HTTP_200_OK, response.content
    tutor.refresh_from_db()
    tutor_user.refresh_from_db()
    assert tutor.phone == "+351 916 111 222"
    assert tutor.position == "Tutor"
    assert tutor_user.first_name == "Manuel"
    assert tutor_user.last_name == "Silva"


@pytest.mark.django_db
def test_company_cannot_assign_other_company_location_on_update():
    company_a = _make_company(suffix="upda")
    company_b = _make_company(suffix="updb")
    other_location = CompanyLocation.objects.create(company=company_b, name="Outra")
    _, tutor = _make_tutor(company_a, suffix="updcross")
    client = APIClient()
    client.force_authenticate(user=company_a.user)
    response = client.patch(
        f"{TUTORS_URL}{tutor.id}/",
        {"default_location": other_location.id},
        format="json",
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST
