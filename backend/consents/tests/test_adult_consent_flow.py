"""Adult mandatory-consent behaviour (spec tests 1-4 + me payload)."""

from __future__ import annotations

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from consents.models import UserConsentAcceptance
from consents.tests.factories import make_adult_required_consent, make_user


@pytest.mark.django_db
def test_adult_without_acceptance_requires_consent_modal():
    """Spec 1: adult without acceptance gets requires_consent_modal = true."""
    make_adult_required_consent()
    director = make_user("dir_consent_1", "dir_consent_1@escola.example", "director")

    client = APIClient()
    client.force_authenticate(user=director)

    me = client.get("/api/me/")
    assert me.status_code == status.HTTP_200_OK
    assert me.data["requires_consent_modal"] is True
    assert me.data["has_pending_required_consents"] is True
    assert me.data["pending_required_consents_count"] == 1
    assert me.data["can_access_operational_area"] is False

    pending = client.get("/api/consents/pending/")
    assert pending.status_code == status.HTTP_200_OK
    assert pending.data["requires_blocking_modal"] is True
    assert len(pending.data["pending_required_consents"]) == 1
    doc = pending.data["pending_required_consents"][0]
    assert doc["title"] == "Consentimento de utilização da plataforma"
    assert doc["version"] == "1.0"
    assert "content" in doc


@pytest.mark.django_db
def test_adult_accepts_and_modal_clears():
    """Spec 2: after accepting, requires_consent_modal becomes false."""
    document = make_adult_required_consent()
    company = make_user("co_consent_2", "co_consent_2@empresa.pt", "company")

    client = APIClient()
    client.force_authenticate(user=company)

    accept = client.post(
        f"/api/consents/{document.id}/accept/",
        HTTP_USER_AGENT="pytest-agent",
    )
    assert accept.status_code == status.HTTP_200_OK
    assert accept.data["requires_consent_modal"] is False
    assert accept.data["can_access_operational_area"] is True

    acceptance = UserConsentAcceptance.objects.get(user=company, consent_document=document)
    assert acceptance.revoked_at is None
    assert acceptance.accepted_user_agent == "pytest-agent"

    me = client.get("/api/me/")
    assert me.data["requires_consent_modal"] is False
    assert me.data["pending_required_consents_count"] == 0


@pytest.mark.django_db
def test_adult_can_review_accepted_consent_in_profile():
    """Spec 3: accepted consent is reviewable in the profile."""
    document = make_adult_required_consent()
    director = make_user("dir_consent_3", "dir_consent_3@escola.example", "director")

    client = APIClient()
    client.force_authenticate(user=director)
    client.post(f"/api/consents/{document.id}/accept/")

    profile = client.get("/api/profile/consents/")
    assert profile.status_code == status.HTTP_200_OK
    assert len(profile.data["accepted"]) == 1
    accepted = profile.data["accepted"][0]
    assert accepted["title"] == document.title
    assert accepted["version"] == document.version
    assert accepted["content"] == document.content
    assert accepted["accepted_at"] is not None
    assert profile.data["pending"] == []


@pytest.mark.django_db
def test_new_active_version_reopens_pending():
    """Spec 4: a new active version makes the consent pending again."""
    v1 = make_adult_required_consent(version="1.0")
    director = make_user("dir_consent_4", "dir_consent_4@escola.example", "director")

    client = APIClient()
    client.force_authenticate(user=director)
    client.post(f"/api/consents/{v1.id}/accept/")
    assert client.get("/api/me/").data["requires_consent_modal"] is False

    # A brand new active version supersedes v1 (which is auto-deactivated).
    v2 = make_adult_required_consent(version="2.0")
    v1.refresh_from_db()
    assert v1.is_active is False
    assert v2.is_active is True

    me = client.get("/api/me/")
    assert me.data["requires_consent_modal"] is True
    pending_ids = [doc["id"] for doc in me.data["pending_required_consents"]]
    assert pending_ids == [v2.id]


@pytest.mark.django_db
def test_student_cannot_accept_adult_consent():
    """A student is rejected from the adult acceptance endpoint."""
    document = make_adult_required_consent()
    student = make_user("stud_consent_accept", "stud_consent_accept@escola.example", "student")

    client = APIClient()
    client.force_authenticate(user=student)
    resp = client.post(f"/api/consents/{document.id}/accept/")
    assert resp.status_code == status.HTTP_403_FORBIDDEN
    assert not UserConsentAcceptance.objects.filter(user=student).exists()
