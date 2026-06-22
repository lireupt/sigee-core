from datetime import timedelta
from unittest.mock import patch

import pytest
from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.settings import api_settings
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.test import APIClient

from users.models import DirectorProfile, Invite, SchoolYear, User


@pytest.mark.django_db
@patch("users.invite_views.send_student_invite_email")
def test_invite_resend_throttled_after_limit(_send_email, throttle_cache, settings):
    director = User.objects.create_user(
        username="dir_thr",
        email="dir_thr@escola.example",
        role="director",
        password="pass",
    )
    DirectorProfile.objects.create(user=director)
    invite = Invite.objects.create(
        email="a11111@escola.example",
        role="student",
        target_role="student",
        status=Invite.STATUS_PENDING,
        token_hash=Invite.hash_token("thr-token-1"),
        expires_at=timezone.now() + timedelta(days=7),
        created_by=director,
        scope_school_year="2025/2026",
    )

    client = APIClient()
    client.force_authenticate(director)

    rest_conf = settings.REST_FRAMEWORK.copy()
    rest_conf["DEFAULT_THROTTLE_CLASSES"] = [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.ScopedRateThrottle",
    ]
    throttle_rates = rest_conf.get("DEFAULT_THROTTLE_RATES", {}).copy()
    throttle_rates["anon"] = "100/hour"
    throttle_rates["invite_resend"] = "2/minute"
    rest_conf["DEFAULT_THROTTLE_RATES"] = throttle_rates

    with override_settings(
        REST_FRAMEWORK=rest_conf,
        DISABLE_THROTTLING=False,
        INVITE_RESEND_COOLDOWN_SECONDS=0,
    ):
        api_settings.reload()
        previous_rates = ScopedRateThrottle.THROTTLE_RATES
        ScopedRateThrottle.THROTTLE_RATES = rest_conf["DEFAULT_THROTTLE_RATES"]
        try:
            first = client.post(f"/api/invites/{invite.id}/resend/")
            second = client.post(f"/api/invites/{invite.id}/resend/")
            blocked = client.post(f"/api/invites/{invite.id}/resend/")
        finally:
            ScopedRateThrottle.THROTTLE_RATES = previous_rates
            api_settings.reload()

    assert first.status_code == status.HTTP_200_OK
    assert second.status_code == status.HTTP_200_OK
    assert blocked.status_code == status.HTTP_429_TOO_MANY_REQUESTS
    assert blocked.data.get("error", {}).get("code")


@pytest.mark.django_db
def test_invite_throttling_does_not_affect_context_endpoint(throttle_cache, settings):
    director = User.objects.create_user(
        username="dir_ctx_thr",
        email="dir_ctx_thr@escola.example",
        role="director",
        password="pass",
    )
    SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    client = APIClient()
    client.force_authenticate(director)

    rest_conf = settings.REST_FRAMEWORK.copy()
    rest_conf["DEFAULT_THROTTLE_CLASSES"] = [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.ScopedRateThrottle",
    ]
    throttle_rates = rest_conf.get("DEFAULT_THROTTLE_RATES", {}).copy()
    throttle_rates["anon"] = "100/hour"
    throttle_rates["invite_resend"] = "1/minute"
    rest_conf["DEFAULT_THROTTLE_RATES"] = throttle_rates

    with override_settings(REST_FRAMEWORK=rest_conf, DISABLE_THROTTLING=False):
        api_settings.reload()
        previous_rates = ScopedRateThrottle.THROTTLE_RATES
        ScopedRateThrottle.THROTTLE_RATES = rest_conf["DEFAULT_THROTTLE_RATES"]
        try:
            resp = client.get("/api/context/")
        finally:
            ScopedRateThrottle.THROTTLE_RATES = previous_rates
            api_settings.reload()

    assert resp.status_code == status.HTTP_200_OK
