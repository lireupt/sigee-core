from datetime import timedelta

import pytest
from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from users.models import Invitation


@pytest.mark.django_db
def test_invitation_validate_throttled(settings, throttle_cache):
    inv = Invitation.objects.create(
        email="throttle@escola.example",
        role="student",
        expires_at=timezone.now() + timedelta(days=1),
    )
    client = APIClient()

    rest_conf = settings.REST_FRAMEWORK.copy()
    throttle_rates = rest_conf.get("DEFAULT_THROTTLE_RATES", {}).copy()
    throttle_rates["invitation_validate"] = "2/minute"
    rest_conf["DEFAULT_THROTTLE_RATES"] = throttle_rates

    with override_settings(REST_FRAMEWORK=rest_conf, DISABLE_THROTTLING=False):
        from rest_framework.settings import api_settings

        api_settings.reload()
        ok1 = client.get(f"/api/invitations/{inv.token}/")
        ok2 = client.get(f"/api/invitations/{inv.token}/")
        blocked = client.get(f"/api/invitations/{inv.token}/")

    assert ok1.status_code == status.HTTP_200_OK
    assert ok2.status_code == status.HTTP_200_OK
    assert blocked.status_code == status.HTTP_429_TOO_MANY_REQUESTS
