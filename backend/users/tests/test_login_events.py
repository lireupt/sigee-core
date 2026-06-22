from unittest.mock import patch

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from tests.helpers.identifiers import valid_nif
from users.models import User, CompanyProfile, LoginEvent


@pytest.fixture(autouse=True)
def escola_school_domain(monkeypatch):
    """Pin school-domain config to escola.example for this module."""
    monkeypatch.setenv("SIGEE_SCHOOL_EMAIL_DOMAIN", "escola.example")
    monkeypatch.setenv("SIGEE_STUDENT_EMAIL_TEMPLATE", "a{process_number}@escola.example")
    monkeypatch.setenv("SIGEE_STUDENT_EMAIL_REGEX", r"^a(?P<process_number>\d+)@escola.example$")
    monkeypatch.setenv("SIGEE_DIRECTOR_EMAIL_REGEX", r"^[a-z]+(?:\.[a-z]+)+@escola.example$")
    monkeypatch.setenv("SIGEE_TECHNICIAN_EMAIL_REGEX", r"^[a-z]+(?:-[a-z]+)+@escola.example$")
    monkeypatch.delenv("AUTH_ALLOWED_EMAIL_DOMAINS", raising=False)


@pytest.mark.django_db
def test_company_login_records_success_event_and_updates_last_login():
    client = APIClient()
    user = User.objects.create_user(
        username="co",
        email="co@example.com",
        password="pass1234",
        role="company",
    )
    CompanyProfile.objects.create(user=user, nif=valid_nif(1), status=CompanyProfile.STATUS_APPROVED)

    resp = client.post("/api/auth/company/login/", {"email": "co@example.com", "password": "pass1234"})
    assert resp.status_code == status.HTTP_200_OK

    user.refresh_from_db()
    assert user.last_login is not None
    assert LoginEvent.objects.filter(user=user, method="password", success=True).exists()


@pytest.mark.django_db
def test_company_login_failure_records_event():
    client = APIClient()
    user = User.objects.create_user(
        username="co2",
        email="co2@example.com",
        password="pass1234",
        role="company",
    )
    CompanyProfile.objects.create(user=user, nif=valid_nif(2), status=CompanyProfile.STATUS_APPROVED)

    resp = client.post("/api/auth/company/login/", {"email": "co2@example.com", "password": "bad"})
    assert resp.status_code == status.HTTP_401_UNAUTHORIZED
    assert LoginEvent.objects.filter(user=user, method="password", success=False).exists()


@pytest.mark.django_db
@patch("users.utils.external_auth.verify_external_id_token")
def test_google_login_updates_last_login_and_records_event(mock_verify):
    mock_verify.return_value = {"raw": {"email": "a12345@escola.example", "email_verified": True, "hd": "escola.example"}}
    user = User.objects.create_user(username="stud", email="a12345@escola.example", role="student", password="pass")
    client = APIClient()

    resp = client.post("/dj-rest-auth/google/", {"id_token": "fake"}, format="json")
    assert resp.status_code == status.HTTP_200_OK

    user.refresh_from_db()
    assert user.last_login is not None
    assert LoginEvent.objects.filter(user=user, method="google", success=True).exists()


@pytest.mark.django_db
def test_google_login_failure_records_event():
    client = APIClient()
    resp = client.post("/dj-rest-auth/google/", {"id_token": ""}, format="json")
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert LoginEvent.objects.filter(method="google", success=False).exists()
