"""P2 — Inactive tutors must be blocked at login and token refresh."""

import pytest
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from users.models import CompanyProfile, CompanyTutor, User


LOGIN_URL = "/api/auth/company/login/"
REFRESH_URL = "/api/auth/refresh/"


def _company():
    user = User.objects.create_user(
        username="owner_inactive_test",
        email="owner_inactive@company.test",
        password="pass",
        role="company",
    )
    return CompanyProfile.objects.create(
        user=user,
        nif="500000002",
        legal_name="Empresa Inactive Test",
        status=CompanyProfile.STATUS_APPROVED,
    )


def _tutor(company, *, is_active=True, suffix="t"):
    user = User.objects.create_user(
        username=f"tutor_inactive_{suffix}",
        email=f"tutor_inactive_{suffix}@company.test",
        password="pass1234",
        role="company_tutor",
    )
    CompanyTutor.objects.create(user=user, company=company, is_active=is_active)
    return user


@pytest.mark.django_db
def test_active_tutor_can_login():
    company = _company()
    _tutor(company, is_active=True)
    client = APIClient()
    response = client.post(LOGIN_URL, {"email": "tutor_inactive_t@company.test", "password": "pass1234"}, format="json")
    assert response.status_code == status.HTTP_200_OK
    assert "access" in response.data


@pytest.mark.django_db
def test_inactive_tutor_cannot_login():
    company = _company()
    _tutor(company, is_active=False, suffix="i")
    client = APIClient()
    response = client.post(LOGIN_URL, {"email": "tutor_inactive_i@company.test", "password": "pass1234"}, format="json")
    assert response.status_code == status.HTTP_401_UNAUTHORIZED


@pytest.mark.django_db
def test_tutor_deactivated_after_session_cannot_refresh():
    company = _company()
    tutor_user = _tutor(company, is_active=True, suffix="r")

    # Obtain a valid refresh token while active.
    refresh = RefreshToken.for_user(tutor_user)

    # Deactivate the tutor.
    tutor_profile = tutor_user.company_tutor
    tutor_profile.is_active = False
    tutor_profile.save(update_fields=["is_active"])

    # Attempting to refresh should now be denied.
    xsrf = "test-xsrf-token"
    client = APIClient()
    client.cookies["refresh_token"] = str(refresh)
    client.cookies["XSRF-TOKEN"] = xsrf
    response = client.post(REFRESH_URL, {}, format="json", HTTP_X_XSRF_TOKEN=xsrf)
    assert response.status_code == status.HTTP_401_UNAUTHORIZED
