import uuid
from datetime import timedelta

import pytest
from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from users.models import Invitation


@pytest.mark.django_db
def test_invitation_session_store_requires_xsrf():
    inv = Invitation.objects.create(email="store@escola.example", role="student")
    client = APIClient()
    resp = client.post(f"/api/invitations/{inv.token}/store/")
    assert resp.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_company_invite_accept_requires_xsrf():
    client = APIClient()
    resp = client.post("/api/company-invites/accept/", {"nif": "123456789"}, format="json")
    assert resp.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_invitation_session_store_rejects_invalid_token(xsrf_headers):
    client = APIClient()
    headers = xsrf_headers(client)
    resp = client.post(f"/api/invitations/{uuid.uuid4()}/store/", **headers)
    assert resp.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_invitation_session_store_rejects_expired_token(xsrf_headers):
    inv = Invitation.objects.create(
        email="expired@escola.example",
        role="student",
        expires_at=timezone.now() - timedelta(days=1),
    )
    client = APIClient()
    headers = xsrf_headers(client)
    resp = client.post(f"/api/invitations/{inv.token}/store/", **headers)
    assert resp.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_company_invite_accept_rejects_invalid_token(xsrf_headers):
    client = APIClient()
    headers = xsrf_headers(client)
    session = client.session
    session["invitation_token"] = str(uuid.uuid4())
    session.save()
    resp = client.post("/api/company-invites/accept/", {"nif": "123456789"}, format="json", **headers)
    assert resp.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_company_invite_accept_rejects_expired_token(xsrf_headers):
    inv = Invitation.objects.create(
        email="expired-company@escola.example",
        role="company",
        expires_at=timezone.now() - timedelta(days=1),
    )
    client = APIClient()
    headers = xsrf_headers(client)
    session = client.session
    session["invitation_token"] = str(inv.token)
    session.save()
    payload = {
        "nif": "123456789",
        "nome_empresa": "ACME",
        "legal_name": "ACME",
        "company_email": "expired-company@escola.example",
        "contact_name": "Ana Silva",
        "contact_email": "ana.silva@empresa.com",
    }
    resp = client.post("/api/company-invites/accept/", payload, format="json", **headers)
    assert resp.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_invitation_session_store_throttled(xsrf_headers, settings, throttle_cache):
    inv = Invitation.objects.create(email="throttle@escola.example", role="student")
    client = APIClient()
    headers = xsrf_headers(client)

    rest_conf = settings.REST_FRAMEWORK.copy()
    throttle_rates = rest_conf.get("DEFAULT_THROTTLE_RATES", {}).copy()
    throttle_rates["invitation_session_store"] = "2/minute"
    rest_conf["DEFAULT_THROTTLE_RATES"] = throttle_rates

    with override_settings(REST_FRAMEWORK=rest_conf, DISABLE_THROTTLING=False):
        from rest_framework.settings import api_settings

        api_settings.reload()
        assert client.post(f"/api/invitations/{inv.token}/store/", **headers).status_code == status.HTTP_200_OK
        assert client.post(f"/api/invitations/{inv.token}/store/", **headers).status_code == status.HTTP_200_OK
        blocked = client.post(f"/api/invitations/{inv.token}/store/", **headers)
        assert blocked.status_code == status.HTTP_429_TOO_MANY_REQUESTS
