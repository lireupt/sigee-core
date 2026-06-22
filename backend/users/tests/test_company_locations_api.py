"""Phase 2 — API tests for company-side location management."""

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


LOCATIONS_URL = "/api/company/locations/"


def _make_company(*, suffix: str = "alpha") -> CompanyProfile:
    user = User.objects.create_user(
        username=f"company_{suffix}",
        email=f"{suffix}@company.test",
        role="company",
        password="pass",
    )
    return CompanyProfile.objects.create(
        user=user,
        nif=f"7{abs(hash(suffix)) % 10**8:08d}"[:9],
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


# ---------------------------------------------------------------------------
# Listing
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_company_lists_only_its_own_locations():
    company_a = _make_company(suffix="alist")
    company_b = _make_company(suffix="blist")
    CompanyLocation.objects.create(company=company_a, name="Localidade Exemplo")
    CompanyLocation.objects.create(company=company_a, name="Cidade Exemplo")
    CompanyLocation.objects.create(company=company_b, name="Outra")

    client = APIClient()
    client.force_authenticate(user=company_a.user)
    response = client.get(LOCATIONS_URL)
    assert response.status_code == status.HTTP_200_OK
    payload = response.json()
    results = payload["results"] if isinstance(payload, dict) and "results" in payload else payload
    names = sorted(item["name"] for item in results)
    assert names == ["Cidade Exemplo", "Localidade Exemplo"]


# ---------------------------------------------------------------------------
# Create
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_company_creates_location():
    company = _make_company(suffix="create1")
    client = APIClient()
    client.force_authenticate(user=company.user)
    response = client.post(
        LOCATIONS_URL,
        {"name": "Localidade Exemplo", "city": "Localidade Exemplo", "address_line": "Rua Principal 1"},
        format="json",
    )
    assert response.status_code == status.HTTP_201_CREATED, response.content
    body = response.json()
    assert body["name"] == "Localidade Exemplo"
    assert body["is_active"] is True
    assert CompanyLocation.objects.filter(company=company, name="Localidade Exemplo").exists()


@pytest.mark.django_db
def test_company_updates_location():
    company = _make_company(suffix="update1")
    location = CompanyLocation.objects.create(
        company=company,
        name="Localidade Exemplo",
        city="Localidade Exemplo",
        address_line="Rua Antiga",
        notes="Antiga nota",
    )
    client = APIClient()
    client.force_authenticate(user=company.user)

    response = client.patch(
        f"{LOCATIONS_URL}{location.id}/",
        {
            "name": "  Cidade Exemplo  ",
            "address": "  Rua Nova 1  ",
            "city": "  Cidade Exemplo  ",
            "postal_code": " 8500-000 ",
            "notes": "  Entrada pelas traseiras  ",
        },
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK, response.content
    body = response.json()
    assert body["name"] == "Cidade Exemplo"
    assert body["address_line"] == "Rua Nova 1"
    assert body["city"] == "Cidade Exemplo"
    assert body["postal_code"] == "8500-000"
    assert body["notes"] == "Entrada pelas traseiras"
    location.refresh_from_db()
    assert location.name == "Cidade Exemplo"
    assert location.address_line == "Rua Nova 1"


@pytest.mark.django_db
def test_company_cannot_create_duplicate_location_name():
    company = _make_company(suffix="dup")
    CompanyLocation.objects.create(company=company, name="Localidade Exemplo")
    client = APIClient()
    client.force_authenticate(user=company.user)
    response = client.post(LOCATIONS_URL, {"name": "Localidade Exemplo"}, format="json")
    # Falls through to the DB unique constraint; DRF surfaces it as 400.
    assert response.status_code in (status.HTTP_400_BAD_REQUEST, status.HTTP_409_CONFLICT)


@pytest.mark.django_db
def test_company_cannot_update_location_to_duplicate_name():
    company = _make_company(suffix="dupupdate")
    CompanyLocation.objects.create(company=company, name="Localidade Exemplo")
    location = CompanyLocation.objects.create(company=company, name="Cidade Exemplo")
    client = APIClient()
    client.force_authenticate(user=company.user)
    response = client.patch(f"{LOCATIONS_URL}{location.id}/", {"name": " Localidade Exemplo "}, format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "name" in response.json()["error"]["fields"]


# ---------------------------------------------------------------------------
# Cross-company isolation
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_company_cannot_read_or_edit_location_of_other_company():
    company_a = _make_company(suffix="isoa")
    company_b = _make_company(suffix="isob")
    other_location = CompanyLocation.objects.create(company=company_b, name="Outra")

    client = APIClient()
    client.force_authenticate(user=company_a.user)
    detail = f"{LOCATIONS_URL}{other_location.id}/"

    assert client.get(detail).status_code == status.HTTP_404_NOT_FOUND
    assert client.patch(detail, {"city": "Hack"}, format="json").status_code == status.HTTP_404_NOT_FOUND
    assert client.delete(detail).status_code == status.HTTP_404_NOT_FOUND


# ---------------------------------------------------------------------------
# Deactivate
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_company_deactivates_location_without_dependencies():
    company = _make_company(suffix="deact1")
    location = CompanyLocation.objects.create(company=company, name="Localidade Exemplo")
    client = APIClient()
    client.force_authenticate(user=company.user)
    response = client.post(f"{LOCATIONS_URL}{location.id}/deactivate/")
    assert response.status_code == status.HTTP_200_OK
    location.refresh_from_db()
    assert location.is_active is False


@pytest.mark.django_db
def test_company_cannot_deactivate_location_with_active_tutors():
    company = _make_company(suffix="deactblk")
    location = CompanyLocation.objects.create(company=company, name="Localidade Exemplo")
    tutor_user, tutor = _make_tutor(company, suffix="loctut")
    tutor.default_location = location
    tutor.save()

    client = APIClient()
    client.force_authenticate(user=company.user)
    response = client.post(f"{LOCATIONS_URL}{location.id}/deactivate/")
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    location.refresh_from_db()
    assert location.is_active is True


# ---------------------------------------------------------------------------
# Hard delete is blocked when there are dependencies
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_company_can_hard_delete_location_without_dependencies():
    company = _make_company(suffix="hdel")
    location = CompanyLocation.objects.create(company=company, name="Localidade Exemplo")
    client = APIClient()
    client.force_authenticate(user=company.user)
    response = client.delete(f"{LOCATIONS_URL}{location.id}/")
    assert response.status_code == status.HTTP_204_NO_CONTENT
    assert not CompanyLocation.objects.filter(id=location.id).exists()


@pytest.mark.django_db
def test_company_cannot_hard_delete_location_with_tutor_default():
    company = _make_company(suffix="hdblk")
    location = CompanyLocation.objects.create(company=company, name="Localidade Exemplo")
    tutor_user, tutor = _make_tutor(company, suffix="hdtut")
    tutor.default_location = location
    tutor.save()

    client = APIClient()
    client.force_authenticate(user=company.user)
    response = client.delete(f"{LOCATIONS_URL}{location.id}/")
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert CompanyLocation.objects.filter(id=location.id).exists()


# ---------------------------------------------------------------------------
# Tutor identity is rejected
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_tutor_cannot_access_locations_endpoint():
    company = _make_company(suffix="tutorblk")
    tutor_user, _ = _make_tutor(company, suffix="reject")
    client = APIClient()
    client.force_authenticate(user=tutor_user)
    assert client.get(LOCATIONS_URL).status_code == status.HTTP_403_FORBIDDEN
    assert client.post(LOCATIONS_URL, {"name": "X"}, format="json").status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_tutor_cannot_patch_location():
    company = _make_company(suffix="tutorpatch")
    location = CompanyLocation.objects.create(company=company, name="Localidade Exemplo")
    tutor_user, _ = _make_tutor(company, suffix="patchreject")
    client = APIClient()
    client.force_authenticate(user=tutor_user)
    assert client.patch(f"{LOCATIONS_URL}{location.id}/", {"name": "X"}, format="json").status_code == status.HTTP_403_FORBIDDEN
