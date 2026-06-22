from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from users.models import Invite, Invitation, User
from tests.helpers.api_errors import get_error_detail


def _make_user(role, email="user@escola.example"):
    return User.objects.create_user(
        username=f"{role}_{email.split('@')[0]}",
        email=email,
        password="pass1234",
        role=role,
    )


@pytest.mark.django_db
@pytest.mark.parametrize(
    "status_value,expected_status,expected_detail",
    [
        (Invite.STATUS_ACCEPTED, status.HTTP_200_OK, "Convite já aceite"),
        (Invite.STATUS_REVOKED, status.HTTP_400_BAD_REQUEST, "Convite revogado."),
        (Invite.STATUS_EXPIRED, status.HTTP_400_BAD_REQUEST, "Convite expirado."),
    ],
)
def test_student_invite_accept_rejects_invalid_status(status_value, expected_status, expected_detail):
    invite = Invite.objects.create(
        email="student@escola.example",
        role="student",
        status=status_value,
        token_hash=Invite.hash_token("raw-token"),
        expires_at=timezone.now() + timedelta(days=1),
    )
    user = _make_user("student", email="student@escola.example")
    client = APIClient()
    client.force_authenticate(user)
    resp = client.post("/api/invites/accept/", {"token": "raw-token"}, format="json")
    assert resp.status_code == expected_status
    detail = resp.data.get("detail", "")
    if isinstance(detail, list):
        detail = " ".join(map(str, detail))
    assert expected_detail in str(detail)


@pytest.mark.django_db
def test_student_invite_accept_marks_expired():
    invite = Invite.objects.create(
        email="student@escola.example",
        role="student",
        status=Invite.STATUS_PENDING,
        token_hash=Invite.hash_token("raw-token"),
        expires_at=timezone.now() - timedelta(minutes=1),
    )
    user = _make_user("student", email="student@escola.example")
    client = APIClient()
    client.force_authenticate(user)
    resp = client.post("/api/invites/accept/", {"token": "raw-token"}, format="json")
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    invite.refresh_from_db()
    assert invite.status == Invite.STATUS_EXPIRED


@pytest.mark.django_db
def test_student_invite_accept_wrong_email_rejected():
    Invite.objects.create(
        email="student@escola.example",
        role="student",
        status=Invite.STATUS_PENDING,
        token_hash=Invite.hash_token("raw-token"),
        expires_at=timezone.now() + timedelta(days=1),
    )
    user = _make_user("student", email="other@escola.example")
    client = APIClient()
    client.force_authenticate(user)
    resp = client.post("/api/invites/accept/", {"token": "raw-token"}, format="json")
    assert resp.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_student_invite_accept_wrong_role_rejected():
    Invite.objects.create(
        email="student@escola.example",
        role="student",
        status=Invite.STATUS_PENDING,
        token_hash=Invite.hash_token("raw-token"),
        expires_at=timezone.now() + timedelta(days=1),
    )
    user = _make_user("company", email="student@escola.example")
    client = APIClient()
    client.force_authenticate(user)
    resp = client.post("/api/invites/accept/", {"token": "raw-token"}, format="json")
    assert resp.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
@pytest.mark.parametrize(
    "invitation_kwargs,expected_detail",
    [
        ({"accepted": True}, "Convite já utilizado."),
        ({"revoked_at": timezone.now()}, "Convite revogado."),
    ],
)
def test_company_invite_accept_rejects_used_or_revoked(xsrf_headers, invitation_kwargs, expected_detail):
    inv = Invitation.objects.create(
        email="company@escola.example",
        role="company",
        expires_at=timezone.now() + timedelta(days=1),
        **invitation_kwargs,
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
        "company_email": "company@escola.example",
        "contact_name": "Ana Silva",
        "contact_email": "ana.silva@empresa.com",
    }
    resp = client.post("/api/company-invites/accept/", payload, format="json", **headers)
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert expected_detail in get_error_detail(resp)


@pytest.mark.django_db
def test_company_invite_accept_marks_expired(xsrf_headers):
    inv = Invitation.objects.create(
        email="company@escola.example",
        role="company",
        expires_at=timezone.now() - timedelta(minutes=1),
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
        "company_email": "company@escola.example",
        "contact_name": "Ana Silva",
        "contact_email": "ana.silva@empresa.com",
    }
    resp = client.post("/api/company-invites/accept/", payload, format="json", **headers)
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    inv.refresh_from_db()
    assert inv.revoked_at is not None


@pytest.mark.django_db
def test_company_invite_accept_wrong_email_rejected(xsrf_headers):
    inv = Invitation.objects.create(
        email="company@escola.example",
        role="company",
        expires_at=timezone.now() + timedelta(days=1),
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
        "company_email": "other@escola.example",
        "contact_name": "Ana Silva",
        "contact_email": "ana.silva@empresa.com",
    }
    resp = client.post("/api/company-invites/accept/", payload, format="json", **headers)
    assert resp.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_company_invite_accept_wrong_role_rejected(xsrf_headers):
    inv = Invitation.objects.create(
        email="company@escola.example",
        role="student",
        expires_at=timezone.now() + timedelta(days=1),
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
        "company_email": "company@escola.example",
        "contact_name": "Ana Silva",
        "contact_email": "ana.silva@empresa.com",
    }
    resp = client.post("/api/company-invites/accept/", payload, format="json", **headers)
    assert resp.status_code == status.HTTP_403_FORBIDDEN
