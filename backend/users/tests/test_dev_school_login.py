import pytest
from django.test import override_settings
from rest_framework import status
from rest_framework.test import APIClient

from users.models import User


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
@override_settings(ALLOW_DEV_PASSWORD_LOGIN=True)
def test_school_password_login_allows_seeded_school_roles_in_dev():
    client = APIClient()
    user = User.objects.create_user(
        username="student_dev_login",
        email="student.dev@escola.example",
        password="Dev123456!",
        role="student",
        first_name="Student",
        last_name="Dev",
    )

    resp = client.post("/api/auth/school/login/", {"email": user.email, "password": "Dev123456!"})

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["user"]["email"] == user.email
    assert resp.data["user"]["role"] == "student"
    assert "refresh_token" in resp.cookies


@pytest.mark.django_db
@override_settings(ALLOW_DEV_PASSWORD_LOGIN=False)
def test_school_password_login_is_disabled_when_setting_is_off():
    client = APIClient()
    user = User.objects.create_user(
        username="student_prod_login",
        email="student.prod@escola.example",
        password="Dev123456!",
        role="student",
    )

    resp = client.post("/api/auth/school/login/", {"email": user.email, "password": "Dev123456!"})

    assert resp.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
@override_settings(ALLOW_DEV_PASSWORD_LOGIN=True)
def test_school_password_login_blocks_company_and_non_school_accounts():
    client = APIClient()
    company = User.objects.create_user(
        username="company_dev_login",
        email="company@escola.example",
        password="Dev123456!",
        role="company",
    )
    outsider = User.objects.create_user(
        username="outsider_dev_login",
        email="outsider@example.com",
        password="Dev123456!",
        role="student",
    )

    company_resp = client.post("/api/auth/school/login/", {"email": company.email, "password": "Dev123456!"})
    outsider_resp = client.post("/api/auth/school/login/", {"email": outsider.email, "password": "Dev123456!"})

    # Login enumeration hardening: blocked roles must look identical to a
    # generic invalid-credentials response.
    assert company_resp.status_code == status.HTTP_401_UNAUTHORIZED
    assert outsider_resp.status_code == status.HTTP_401_UNAUTHORIZED
