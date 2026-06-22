import pytest
from django.urls import reverse
from unittest.mock import patch
from rest_framework import status
from rest_framework.test import APIClient

from users.models import Invitation, User


def make_claims(email, email_verified=True, hd="aesilves.pt"):
    return {"raw": {"email": email, "email_verified": email_verified, "hd": hd}}


@pytest.fixture(autouse=True)
def aesilves_school_domain(monkeypatch):
    """Pin all school-domain config to aesilves.pt for this module.

    Tests here use @aesilves.pt emails and rely on the domain check passing.
    Without this fixture, tests would break if the package defaults change.
    """
    monkeypatch.setenv("SIGEE_SCHOOL_EMAIL_DOMAIN", "aesilves.pt")
    monkeypatch.setenv("SIGEE_STUDENT_EMAIL_TEMPLATE", "a{process_number}@aesilves.pt")
    monkeypatch.setenv("SIGEE_STUDENT_EMAIL_REGEX", r"^a(?P<process_number>\d+)@aesilves\.pt$")
    monkeypatch.setenv("SIGEE_DIRECTOR_EMAIL_REGEX", r"^[a-z]+(?:\.[a-z]+)+@aesilves\.pt$")
    monkeypatch.setenv("SIGEE_TECHNICIAN_EMAIL_REGEX", r"^[a-z]+(?:-[a-z]+)+@aesilves\.pt$")
    monkeypatch.delenv("AUTH_ALLOWED_EMAIL_DOMAINS", raising=False)


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def mock_verify(monkeypatch):
    def _mock(claims):
        def inner(provider, token):
            return claims

        monkeypatch.setattr("users.utils.external_auth.verify_external_id_token", inner)

    return _mock


@pytest.mark.django_db
def test_google_blocked_for_non_school_domain(api_client, mock_verify):
    mock_verify(make_claims("company@gmail.com"))

    resp = api_client.post(reverse("google_login_api"), {"id_token": "dummy"})

    assert resp.status_code == status.HTTP_403_FORBIDDEN
    assert "Login Google exclusivo" in resp.data["detail"]
    assert not User.objects.filter(email__iexact="company@gmail.com").exists()


@pytest.mark.django_db
def test_student_email_allowed_without_invite(api_client, mock_verify):
    mock_verify(make_claims("a12345@aesilves.pt"))

    resp = api_client.post(reverse("google_login_api"), {"id_token": "dummy"})

    assert resp.status_code == status.HTTP_200_OK
    user = User.objects.get(email__iexact="a12345@aesilves.pt")
    assert user.role == "student"


@pytest.mark.django_db
def test_director_without_invite_blocked(api_client, mock_verify):
    mock_verify(make_claims("dir@aesilves.pt"))

    resp = api_client.post(reverse("google_login_api"), {"id_token": "dummy"})

    assert resp.status_code == status.HTTP_403_FORBIDDEN
    assert "convite ativo" in resp.data["detail"].lower()
    assert not User.objects.filter(email__iexact="dir@aesilves.pt").exists()


@pytest.mark.django_db
def test_director_with_invite_allowed(api_client, mock_verify):
    inv = Invitation.objects.create(email="dir@aesilves.pt", role="director")
    mock_verify(make_claims(inv.email))

    resp = api_client.post(reverse("google_login_api"), {"id_token": "dummy"})

    assert resp.status_code == status.HTTP_200_OK
    user = User.objects.get(email__iexact=inv.email)
    assert user.role == "director"
    inv.refresh_from_db()
    assert inv.accepted is True


@pytest.mark.django_db
def test_existing_company_user_blocked(api_client, mock_verify):
    User.objects.create_user(
        username="co",
        email="co@aesilves.pt",
        password="pass1234",
        role="company",
    )
    mock_verify(make_claims("co@aesilves.pt"))

    resp = api_client.post(reverse("google_login_api"), {"id_token": "dummy"})

    assert resp.status_code == status.HTTP_403_FORBIDDEN
    assert "empresa" in resp.data["detail"].lower()


@pytest.mark.django_db
def test_existing_school_user_allowed_without_invite(api_client, mock_verify):
    user = User.objects.create_user(
        username="student1",
        email="student1@aesilves.pt",
        password="pass1234",
        role="student",
    )
    mock_verify(make_claims(user.email))

    resp = api_client.post(reverse("google_login_api"), {"id_token": "dummy"})

    assert resp.status_code == status.HTTP_200_OK
    user.refresh_from_db()
    assert user.role == "student"


@pytest.mark.django_db
def test_google_login_rejects_duplicate_email_ambiguity(api_client, mock_verify):
    User.objects.create_user(
        username="dup_google_a",
        email="dup_google@aesilves.pt",
        password="pass1234",
        role="student",
    )
    User.objects.create_user(
        username="dup_google_b",
        email="dup_google@aesilves.pt",
        password="pass1234",
        role="director",
    )
    mock_verify(make_claims("dup_google@aesilves.pt"))

    resp = api_client.post(reverse("google_login_api"), {"id_token": "dummy"})

    assert resp.status_code == status.HTTP_409_CONFLICT
    assert resp.data["code"] == "duplicate_email_manual_review_required"
