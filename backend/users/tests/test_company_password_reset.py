from datetime import timedelta

import pytest
from django.conf import settings
from django.core import mail
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from users.models import PasswordResetToken, User


@pytest.mark.django_db
def test_company_password_reset_request_sends_email_and_creates_token():
    client = APIClient()
    user = User.objects.create_user(
        username="co",
        email="company@example.com",
        password="oldpass",
        role="company",
    )

    resp = client.post("/api/auth/company/password/reset/", {"email": "company@example.com"})
    assert resp.status_code == status.HTTP_200_OK
    assert PasswordResetToken.objects.filter(user=user).count() == 1
    assert len(mail.outbox) == 1


@pytest.mark.django_db
def test_company_password_reset_request_neutral_for_unknown_email():
    client = APIClient()
    resp = client.post("/api/auth/company/password/reset/", {"email": "missing@example.com"})
    assert resp.status_code == status.HTTP_200_OK
    assert PasswordResetToken.objects.count() == 0
    assert len(mail.outbox) == 0


@pytest.mark.django_db
def test_company_password_reset_request_ignored_for_non_company():
    client = APIClient()
    User.objects.create_user(
        username="student",
        email="student@example.com",
        password="pass1234",
        role="student",
    )

    resp = client.post("/api/auth/company/password/reset/", {"email": "student@example.com"})
    assert resp.status_code == status.HTTP_200_OK
    assert PasswordResetToken.objects.count() == 0
    assert len(mail.outbox) == 0


@pytest.mark.django_db
def test_company_password_reset_confirm_success_and_reuse_denied():
    client = APIClient()
    user = User.objects.create_user(
        username="co2",
        email="company2@example.com",
        password="oldpass",
        role="company",
    )
    raw_token, token = PasswordResetToken.issue_for_user(user)
    uid = urlsafe_base64_encode(force_bytes(user.pk))

    resp = client.post(
        "/api/auth/company/password/reset/confirm/",
        {"uid": uid, "token": raw_token, "password1": "NewPass123!", "password2": "NewPass123!"},
    )
    assert resp.status_code == status.HTTP_200_OK
    user.refresh_from_db()
    assert user.check_password("NewPass123!")

    reuse = client.post(
        "/api/auth/company/password/reset/confirm/",
        {"uid": uid, "token": raw_token, "password1": "AnotherPass123!", "password2": "AnotherPass123!"},
    )
    assert reuse.status_code == status.HTTP_400_BAD_REQUEST
    token.refresh_from_db()
    assert token.used_at is not None


@pytest.mark.django_db
def test_company_password_reset_confirm_expired_denied():
    client = APIClient()
    user = User.objects.create_user(
        username="co3",
        email="company3@example.com",
        password="oldpass",
        role="company",
    )
    raw_token, token = PasswordResetToken.issue_for_user(user)
    token.expires_at = timezone.now() - timedelta(minutes=1)
    token.save(update_fields=["expires_at"])
    uid = urlsafe_base64_encode(force_bytes(user.pk))

    resp = client.post(
        "/api/auth/company/password/reset/confirm/",
        {"uid": uid, "token": raw_token, "password1": "NewPass123!", "password2": "NewPass123!"},
    )
    assert resp.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_company_password_reset_blacklists_refresh_tokens():
    client = APIClient()
    user = User.objects.create_user(
        username="co4",
        email="company4@example.com",
        password="oldpass",
        role="company",
    )
    RefreshToken.for_user(user)
    raw_token, _ = PasswordResetToken.issue_for_user(user)
    uid = urlsafe_base64_encode(force_bytes(user.pk))

    resp = client.post(
        "/api/auth/company/password/reset/confirm/",
        {"uid": uid, "token": raw_token, "password1": "NewPass123!", "password2": "NewPass123!"},
    )
    assert resp.status_code == status.HTTP_200_OK

    from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken

    assert BlacklistedToken.objects.exists()


@pytest.mark.django_db
def test_company_password_reset_request_throttled(throttle_cache):
    client = APIClient()
    rest_conf = settings.REST_FRAMEWORK.copy()
    throttle_rates = rest_conf.get("DEFAULT_THROTTLE_RATES", {}).copy()
    throttle_rates["company_password_reset"] = "2/minute"
    rest_conf["DEFAULT_THROTTLE_RATES"] = throttle_rates
    rest_conf["DEFAULT_THROTTLE_CLASSES"] = (
        "rest_framework.throttling.AnonRateThrottle",
        "users.throttles.CompanyPasswordResetThrottle",
    )

    cache.clear()
    with override_settings(REST_FRAMEWORK=rest_conf, DISABLE_THROTTLING=False):
        from rest_framework.settings import api_settings

        api_settings.reload()
        for _ in range(2):
            resp = client.post("/api/auth/company/password/reset/", {"email": "throttle@example.com"})
            assert resp.status_code == status.HTTP_200_OK

        blocked = client.post("/api/auth/company/password/reset/", {"email": "throttle@example.com"})
        assert blocked.status_code == status.HTTP_429_TOO_MANY_REQUESTS
