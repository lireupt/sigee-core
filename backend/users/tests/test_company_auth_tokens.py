from datetime import timedelta

import pytest
from django.conf import settings
from django.test import override_settings
from django.core.cache import cache
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from users.models import User, CompanyProfile, Invitation


@pytest.mark.django_db
def test_company_login_allows_pending_company_before_approval():
    client = APIClient()
    company = User.objects.create_user(
        username="pendingco",
        email="pending@example.com",
        password="pass1234",
        role="company",
    )
    CompanyProfile.objects.create(user=company, nif="123456789", status=CompanyProfile.STATUS_PENDING)

    resp = client.post("/api/auth/company/login/", {"email": "pending@example.com", "password": "pass1234"})
    assert resp.status_code == status.HTTP_200_OK
    assert "access" in resp.data
    assert "refresh_token" in resp.cookies


@pytest.mark.django_db
def test_company_login_allows_rejected_company_to_review_profile():
    client = APIClient()
    company = User.objects.create_user(
        username="rejco",
        email="rej@example.com",
        password="pass1234",
        role="company",
    )
    CompanyProfile.objects.create(
        user=company,
        nif="987654321",
        status=CompanyProfile.STATUS_REJECTED,
        rejection_reason="Faltam documentos",
    )

    resp = client.post("/api/auth/company/login/", {"email": "rej@example.com", "password": "pass1234"})
    assert resp.status_code == status.HTTP_200_OK
    assert "access" in resp.data


@pytest.mark.django_db
def test_company_login_approved_sets_refresh_cookie_and_access():
    client = APIClient()
    company = User.objects.create_user(
        username="okco",
        email="ok@example.com",
        password="pass1234",
        role="company",
    )
    CompanyProfile.objects.create(user=company, nif="111222333", status=CompanyProfile.STATUS_APPROVED)

    resp = client.post("/api/auth/company/login/", {"email": "ok@example.com", "password": "pass1234"})
    assert resp.status_code == status.HTTP_200_OK
    assert "access" in resp.data
    assert "refresh_token" in resp.cookies


@pytest.mark.django_db
def test_company_login_rejects_duplicate_email_ambiguity():
    client = APIClient()
    first = User.objects.create_user(
        username="dupco1",
        email="dupco@example.com",
        password="pass1234",
        role="company",
    )
    second = User.objects.create_user(
        username="dupco2",
        email="dupco@example.com",
        password="pass1234",
        role="company",
    )
    CompanyProfile.objects.create(user=first, nif="111111111", status=CompanyProfile.STATUS_APPROVED)
    CompanyProfile.objects.create(user=second, nif="222222222", status=CompanyProfile.STATUS_APPROVED)

    # Login enumeration hardening: duplicate-email must look identical to a
    # generic invalid-credentials response (no 409, no special code).
    resp = client.post("/api/auth/company/login/", {"email": "dupco@example.com", "password": "pass1234"})
    assert resp.status_code == status.HTTP_401_UNAUTHORIZED
    assert resp.data["detail"] == "Credenciais inválidas."
    assert "code" not in resp.data


@pytest.mark.django_db
def test_refresh_uses_cookie_and_rotates():
    client = APIClient()
    company = User.objects.create_user(
        username="rotco",
        email="rot@example.com",
        password="pass1234",
        role="company",
    )
    CompanyProfile.objects.create(user=company, nif="222333444", status=CompanyProfile.STATUS_APPROVED)

    login = client.post("/api/auth/company/login/", {"email": "rot@example.com", "password": "pass1234"})
    assert login.status_code == 200
    first_cookie = login.cookies.get("refresh_token").value
    xsrf = login.cookies.get("XSRF-TOKEN").value

    refresh_resp = client.post("/api/auth/refresh/", HTTP_X_XSRF_TOKEN=xsrf)
    assert refresh_resp.status_code == 200
    assert "access" in refresh_resp.data
    rotated_cookie = refresh_resp.cookies.get("refresh_token").value
    assert rotated_cookie != first_cookie

    # Using old refresh should now fail due to blacklist/rotation
    client.cookies["refresh_token"] = first_cookie
    old_resp = client.post("/api/auth/refresh/", HTTP_X_XSRF_TOKEN=xsrf)
    assert old_resp.status_code == status.HTTP_401_UNAUTHORIZED


@pytest.mark.django_db
def test_logout_blacklists_and_clears_cookie():
    client = APIClient()
    company = User.objects.create_user(
        username="logoutco",
        email="logout@example.com",
        password="pass1234",
        role="company",
    )
    CompanyProfile.objects.create(user=company, nif="333444555", status=CompanyProfile.STATUS_APPROVED)

    login = client.post("/api/auth/company/login/", {"email": "logout@example.com", "password": "pass1234"})
    assert login.status_code == 200
    xsrf = login.cookies.get("XSRF-TOKEN").value

    logout_forbidden = client.post("/api/auth/logout/")
    assert logout_forbidden.status_code == status.HTTP_403_FORBIDDEN

    logout_resp = client.post("/api/auth/logout/", HTTP_X_XSRF_TOKEN=xsrf)
    assert logout_resp.status_code == 200
    assert "refresh_token" not in logout_resp.cookies or logout_resp.cookies["refresh_token"].value == ""

    refresh_resp = client.post("/api/auth/refresh/", HTTP_X_XSRF_TOKEN=xsrf)
    assert refresh_resp.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN)


@pytest.mark.django_db
def test_refresh_requires_xsrf_token():
    client = APIClient()
    company = User.objects.create_user(
        username="xsrfco",
        email="xsrf@example.com",
        password="pass1234",
        role="company",
    )
    CompanyProfile.objects.create(user=company, nif="444555666", status=CompanyProfile.STATUS_APPROVED)

    login = client.post("/api/auth/company/login/", {"email": "xsrf@example.com", "password": "pass1234"})
    assert login.status_code == 200
    xsrf = login.cookies.get("XSRF-TOKEN").value

    missing_header = client.post("/api/auth/refresh/")
    assert missing_header.status_code == status.HTTP_403_FORBIDDEN

    ok_resp = client.post("/api/auth/refresh/", HTTP_X_XSRF_TOKEN=xsrf)
    assert ok_resp.status_code == status.HTTP_200_OK


@pytest.mark.django_db
def test_logout_requires_xsrf_token():
    client = APIClient()
    company = User.objects.create_user(
        username="xsrfout",
        email="xsrfout@example.com",
        password="pass1234",
        role="company",
    )
    CompanyProfile.objects.create(user=company, nif="555666777", status=CompanyProfile.STATUS_APPROVED)

    login = client.post("/api/auth/company/login/", {"email": "xsrfout@example.com", "password": "pass1234"})
    assert login.status_code == 200
    xsrf = login.cookies.get("XSRF-TOKEN").value

    forbidden = client.post("/api/auth/logout/")
    assert forbidden.status_code == status.HTTP_403_FORBIDDEN

    ok_resp = client.post("/api/auth/logout/", HTTP_X_XSRF_TOKEN=xsrf)
    assert ok_resp.status_code == status.HTTP_200_OK


@pytest.mark.django_db
def test_company_login_throttled(throttle_cache):
    client = APIClient()
    rest_conf = settings.REST_FRAMEWORK.copy()
    throttle_rates = rest_conf.get("DEFAULT_THROTTLE_RATES", {}).copy()
    throttle_rates["company_login"] = "2/minute"
    rest_conf["DEFAULT_THROTTLE_RATES"] = throttle_rates
    rest_conf["DEFAULT_THROTTLE_CLASSES"] = (
        "rest_framework.throttling.AnonRateThrottle",
        "users.throttles.CompanyLoginThrottle",
    )

    cache.clear()
    with override_settings(REST_FRAMEWORK=rest_conf, DISABLE_THROTTLING=False):
        from rest_framework.settings import api_settings
        api_settings.reload()
        for _ in range(2):
            resp = client.post("/api/auth/company/login/", {"email": "throttle@example.com", "password": "bad"})
            assert resp.status_code in (
                status.HTTP_400_BAD_REQUEST,
                status.HTTP_401_UNAUTHORIZED,
                status.HTTP_403_FORBIDDEN,
            )

        blocked = client.post("/api/auth/company/login/", {"email": "throttle@example.com", "password": "bad"})
        assert blocked.status_code == status.HTTP_429_TOO_MANY_REQUESTS


@pytest.mark.django_db
def test_invitation_expired_or_used_blocked():
    expired = Invitation.objects.create(
        email="c1@example.com",
        role="company",
        expires_at=timezone.now() - timedelta(hours=1),
    )
    client = APIClient()
    resp = client.post(
        "/api/companies/invite-signup/",
        {
            "invitation_token": str(expired.token),
            "nif": "123456789",
            "company_name": "ACME",
            "password": "Pass123!",
            "password2": "Pass123!",
            "legal_name": "ACME",
            "company_email": "c1@example.com",
            "contact_name": "Ana Silva",
            "contact_email": "ana.silva@empresa.com",
        },
    )
    assert resp.status_code == status.HTTP_410_GONE

    invite = Invitation.objects.create(
        email="c2@example.com",
        role="company",
        expires_at=timezone.now() + timedelta(hours=1),
        accepted=True,
    )
    resp2 = client.post(
        "/api/companies/invite-signup/",
        {
            "invitation_token": str(invite.token),
            "nif": "123456780",
            "company_name": "ACME2",
            "password": "Pass123!",
            "password2": "Pass123!",
            "legal_name": "ACME2",
            "company_email": "c2@example.com",
            "contact_name": "Ana Silva",
            "contact_email": "ana.silva@empresa.com",
        },
    )
    assert resp2.status_code == status.HTTP_410_GONE


@pytest.mark.django_db
def test_invitation_signup_creates_pending_profile():
    invite = Invitation.objects.create(
        email="c3@example.com",
        role="company",
        expires_at=timezone.now() + timedelta(hours=1),
    )
    client = APIClient()
    resp = client.post(
        "/api/companies/invite-signup/",
        {
            "invitation_token": str(invite.token),
            "nif": "123456781",
            "company_name": "ACME3",
            "password": "Pass123!",
            "password2": "Pass123!",
            "legal_name": "ACME3",
            "company_email": "c3@example.com",
            "contact_name": "Ana Silva",
            "contact_email": "ana.silva@empresa.com",
        },
    )
    assert resp.status_code == status.HTTP_201_CREATED
    user = User.objects.get(email="c3@example.com")
    profile = user.company_profile
    assert profile.status == CompanyProfile.STATUS_PENDING
    invite.refresh_from_db()
    assert invite.accepted is True


@pytest.mark.django_db
def test_invitation_signup_rejects_duplicate_email_ambiguity():
    invite = Invitation.objects.create(
        email="dupinvite@example.com",
        role="company",
        expires_at=timezone.now() + timedelta(hours=1),
    )
    first = User.objects.create_user(
        username="dupinvite1",
        email="dupinvite@example.com",
        password="pass1234",
        role="company",
    )
    second = User.objects.create_user(
        username="dupinvite2",
        email="dupinvite@example.com",
        password="pass1234",
        role="company",
    )
    CompanyProfile.objects.create(user=first, nif="666111111", status=CompanyProfile.STATUS_APPROVED)
    CompanyProfile.objects.create(user=second, nif="666222222", status=CompanyProfile.STATUS_PENDING)

    client = APIClient()
    resp = client.post(
        "/api/companies/invite-signup/",
        {
            "invitation_token": str(invite.token),
            "nif": "123456782",
            "company_name": "Dup Invite",
            "password": "Pass123!",
            "password2": "Pass123!",
            "legal_name": "Dup Invite",
            "company_email": "dupinvite@example.com",
            "contact_name": "Ana Silva",
            "contact_email": "ana.silva@empresa.com",
        },
    )
    assert resp.status_code == status.HTTP_409_CONFLICT
    assert resp.data["code"] == "duplicate_email_manual_review_required"


@pytest.mark.django_db
def test_invitation_signup_rejects_non_company_role():
    invite = Invitation.objects.create(
        email="student@escola.example",
        role="student",
        expires_at=timezone.now() + timedelta(hours=1),
    )
    client = APIClient()
    resp = client.post(
        "/api/companies/invite-signup/",
        {
            "invitation_token": str(invite.token),
            "nif": "123456789",
            "company_name": "ACME",
            "password": "Pass123!",
            "password2": "Pass123!",
            "legal_name": "ACME",
            "company_email": "student@escola.example",
            "contact_name": "Ana Silva",
            "contact_email": "ana.silva@empresa.com",
        },
    )
    assert resp.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_invitation_signup_duplicate_nif_rejected():
    existing_user = User.objects.create_user(
        username="existingco",
        email="existing@example.com",
        password="pass1234",
        role="company",
    )
    CompanyProfile.objects.create(user=existing_user, nif="123456789", status=CompanyProfile.STATUS_APPROVED)

    invite = Invitation.objects.create(
        email="newco@example.com",
        role="company",
        expires_at=timezone.now() + timedelta(hours=1),
    )
    client = APIClient()
    resp = client.post(
        "/api/companies/invite-signup/",
        {
            "invitation_token": str(invite.token),
            "nif": "123456789",
            "company_name": "ACME",
            "password": "Pass123!",
            "password2": "Pass123!",
            "legal_name": "ACME",
            "company_email": "newco@example.com",
            "contact_name": "Ana Silva",
            "contact_email": "ana.silva@empresa.com",
        },
    )
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "O NIF já existe associado" in resp.data.get("detail", "")
