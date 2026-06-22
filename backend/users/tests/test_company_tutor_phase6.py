"""Phase 6 — real V2 invite flow + hardening for the Company Tutor program.

Covers:
- empresa cria convite (email pendente, isolamento por empresa);
- tutor aceita convite (cria User + CompanyTutor + marca convite aceite);
- reenvio gera novo token + incrementa contador;
- revoke transiciona o estado;
- duplicação (email com utilizador existente, convite pendente duplicado);
- expiração automática;
- hardening: tutor não consegue gerir convites; empresa A não vê convites da
  empresa B; aceitar convite duas vezes falha; aceitar convite revogado falha;
- comando ``company_tutor_program_status`` corre sem crashes.
"""

from datetime import timedelta
from io import StringIO

import pytest
from django.core import mail
from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from users.models import (
    CompanyLocation,
    CompanyProfile,
    CompanyTutor,
    Invite,
    User,
)


INVITES_URL = "/api/company/tutor-invites/"
ACCEPT_URL = "/api/tutor-invites/accept/"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _company(*, suffix: str, uses_tutors: bool = True) -> CompanyProfile:
    user = User.objects.create_user(
        username=f"co_{suffix}",
        email=f"{suffix}@company.test",
        role="company",
        password="pass",
    )
    return CompanyProfile.objects.create(
        user=user,
        nif=f"3{abs(hash(suffix)) % 10**8:08d}"[:9],
        legal_name=f"Empresa {suffix}",
        company_email=f"{suffix}@company.test",
        contact_name="C",
        contact_email="c@c.test",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
        uses_tutors=uses_tutors,
    )


def _create_invite_via_api(client, payload=None):
    data = {
        "email": "tutor.new@company.test",
        "first_name": "Manuel",
        "last_name": "Silva",
        "phone": "+351 912 000 000",
        "position": "Tutor",
    }
    data.update(payload or {})
    return client.post(INVITES_URL, data, format="json")


# ---------------------------------------------------------------------------
# Create + send
# ---------------------------------------------------------------------------


@pytest.mark.django_db
@override_settings(FRONTEND_BASE_URL="http://localhost:5173")
def test_company_creates_tutor_invite_and_email_is_sent(mailoutbox=None):
    company = _company(suffix="inv1")
    client = APIClient()
    client.force_authenticate(user=company.user)
    response = _create_invite_via_api(client, {
        "email": "TUTOR.NEW@company.test",
        "first_name": "Manuel",
        "last_name": "Silva",
        "phone": "+351 912 000 000",
        "position": "Diretor de unidade",
    })
    assert response.status_code == status.HTTP_201_CREATED, response.content
    body = response.json()
    assert body["status"] == Invite.STATUS_PENDING
    assert body["email"] == "tutor.new@company.test"
    invite = Invite.objects.get(pk=body["id"])
    assert invite.meta["company_id"] == company.id
    assert invite.meta["first_name"] == "Manuel"
    assert invite.target_role == "company_tutor"
    assert len(mail.outbox) == 1
    message = mail.outbox[0]
    assert "company_tutor" not in message.subject
    assert "company_tutor" not in message.body
    assert "Tutor da empresa" in message.subject
    assert "Tutor da empresa" in message.body


@pytest.mark.django_db
def test_company_tutor_invite_requires_required_profile_fields():
    company = _company(suffix="req")
    client = APIClient()
    client.force_authenticate(user=company.user)

    for field in ("first_name", "last_name", "phone", "position"):
        response = _create_invite_via_api(client, {"email": f"{field}@company.test", field: ""})
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert field in response.json()["error"]["fields"]


@pytest.mark.django_db
def test_company_tutor_invite_requires_location_when_company_has_active_locations():
    company = _company(suffix="reqloc")
    CompanyLocation.objects.create(company=company, name="Unidade ativa")
    client = APIClient()
    client.force_authenticate(user=company.user)

    response = _create_invite_via_api(client, {"email": "loc-required@company.test"})
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "default_location" in response.json()["error"]["fields"]


@pytest.mark.django_db
def test_company_cannot_invite_email_with_existing_user():
    company = _company(suffix="inv2")
    User.objects.create_user(
        username="taken_user",
        email="taken@company.test",
        role="company",
        password="pass",
    )
    client = APIClient()
    client.force_authenticate(user=company.user)
    response = _create_invite_via_api(client, {"email": "taken@company.test"})
    assert response.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_company_cannot_invite_same_email_while_pending():
    company = _company(suffix="inv3")
    client = APIClient()
    client.force_authenticate(user=company.user)
    first = _create_invite_via_api(client, {"email": "dup@company.test"})
    assert first.status_code == status.HTTP_201_CREATED
    second = _create_invite_via_api(client, {"email": "dup@company.test"})
    assert second.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_company_cannot_attach_location_from_other_company():
    company_a = _company(suffix="invA")
    company_b = _company(suffix="invB")
    other_location = CompanyLocation.objects.create(company=company_b, name="Outra")
    client = APIClient()
    client.force_authenticate(user=company_a.user)
    response = _create_invite_via_api(client, {
        "email": "x@company.test",
        "default_location": other_location.id,
    })
    assert response.status_code == status.HTTP_400_BAD_REQUEST


# ---------------------------------------------------------------------------
# Listing / isolation
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_company_lists_only_its_own_invites():
    company_a = _company(suffix="lstA")
    company_b = _company(suffix="lstB")
    for c, email in [(company_a, "ta@x.test"), (company_b, "tb@x.test")]:
        client = APIClient()
        client.force_authenticate(user=c.user)
        _create_invite_via_api(client, {"email": email})

    client = APIClient()
    client.force_authenticate(user=company_a.user)
    response = client.get(INVITES_URL)
    assert response.status_code == status.HTTP_200_OK
    body = response.json()
    results = body["results"] if isinstance(body, dict) and "results" in body else body
    emails = {row["email"] for row in results}
    assert emails == {"ta@x.test"}


@pytest.mark.django_db
def test_tutor_account_cannot_access_invite_endpoints():
    company = _company(suffix="trj")
    tutor_user = User.objects.create_user(
        username="tu_trj",
        email="tu_trj@company.test",
        role="company_tutor",
        password="pass",
    )
    CompanyTutor.objects.create(user=tutor_user, company=company)
    client = APIClient()
    client.force_authenticate(user=tutor_user)
    assert client.get(INVITES_URL).status_code == status.HTTP_403_FORBIDDEN
    assert client.post(
        INVITES_URL, {"email": "x@x.test"}, format="json"
    ).status_code == status.HTTP_403_FORBIDDEN


# ---------------------------------------------------------------------------
# Resend / revoke
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_resend_invite_regenerates_token_and_increments_counter():
    company = _company(suffix="rs1")
    client = APIClient()
    client.force_authenticate(user=company.user)
    created = _create_invite_via_api(client, {"email": "resend@company.test"})
    invite_id = created.json()["id"]
    invite_before = Invite.objects.get(pk=invite_id)
    original_token_hash = invite_before.token_hash
    original_count = invite_before.resend_count or 0

    response = client.post(f"{INVITES_URL}{invite_id}/resend/", format="json")
    assert response.status_code == status.HTTP_200_OK
    invite_after = Invite.objects.get(pk=invite_id)
    assert invite_after.token_hash != original_token_hash
    assert invite_after.resend_count == original_count + 1


@pytest.mark.django_db
def test_revoke_invite_marks_status_revoked():
    company = _company(suffix="rv1")
    client = APIClient()
    client.force_authenticate(user=company.user)
    created = _create_invite_via_api(client, {"email": "revoke@company.test"})
    invite_id = created.json()["id"]
    response = client.post(f"{INVITES_URL}{invite_id}/revoke/", format="json")
    assert response.status_code == status.HTTP_200_OK
    invite = Invite.objects.get(pk=invite_id)
    assert invite.status == Invite.STATUS_REVOKED


# ---------------------------------------------------------------------------
# Accept flow
# ---------------------------------------------------------------------------


def _create_invite_directly(company, *, email="ac@company.test", location=None, raw_token="raw-token-123"):
    return Invite.objects.create(
        email=email,
        role="company_tutor",
        target_role="company_tutor",
        status=Invite.STATUS_PENDING,
        token_hash=Invite.hash_token(raw_token),
        expires_at=timezone.now() + timedelta(days=7),
        created_by=company.user,
        meta={
            "company_id": company.id,
            "default_location_id": location.id if location else None,
            "phone": "+351 912 000 000",
            "position": "Tutor",
            "first_name": "Manuel",
            "last_name": "Silva",
        },
    )


@pytest.mark.django_db
def test_tutor_invite_accept_creates_user_and_tutor():
    company = _company(suffix="ac1")
    location = CompanyLocation.objects.create(company=company, name="Localidade Exemplo")
    _create_invite_directly(company, email="ac1@tutor.test", location=location, raw_token="tk-1")

    client = APIClient()
    response = client.post(
        ACCEPT_URL,
            {
                "token": "tk-1",
                "password": "Strong-Pass-9",
                "password_confirm": "Strong-Pass-9",
            },
        format="json",
    )
    assert response.status_code == status.HTTP_201_CREATED, response.content
    user = User.objects.get(email="ac1@tutor.test")
    assert user.role == "company_tutor"
    assert user.first_name == "Manuel"
    assert user.last_name == "Silva"
    assert user.check_password("Strong-Pass-9")
    tutor = CompanyTutor.objects.get(user=user)
    assert tutor.company_id == company.id
    assert tutor.default_location_id == location.id
    assert tutor.phone == "+351 912 000 000"
    assert tutor.position == "Tutor"
    invite = Invite.objects.get(email="ac1@tutor.test")
    assert invite.status == Invite.STATUS_ACCEPTED
    assert invite.accepted_by_id == user.id


@pytest.mark.django_db
def test_tutor_invite_accept_invalid_payload_returns_field_errors():
    company = _company(suffix="badpayload")
    _create_invite_directly(company, email="badpayload@tutor.test", raw_token="tk-badpayload")

    client = APIClient()
    response = client.post(
        ACCEPT_URL,
        {"token": "tk-badpayload", "password": "Strong-Pass-9", "password_confirm": "different"},
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "password_confirm" in response.json()["error"]["fields"]


@pytest.mark.django_db
def test_tutor_invite_accept_metadata_endpoint_prefills_invite_data():
    company = _company(suffix="meta")
    location = CompanyLocation.objects.create(company=company, name="Unidade Meta")
    _create_invite_directly(company, email="meta@tutor.test", location=location, raw_token="tk-meta")

    client = APIClient()
    response = client.get(ACCEPT_URL, {"token": "tk-meta"})

    assert response.status_code == status.HTTP_200_OK
    body = response.json()
    assert body["email"] == "meta@tutor.test"
    assert body["first_name"] == "Manuel"
    assert body["first_name_locked"] is True
    assert body["default_location_name"] == "Unidade Meta"


@pytest.mark.django_db
def test_tutor_invite_accept_rejects_bad_token():
    client = APIClient()
    response = client.post(ACCEPT_URL, {"token": "nope", "password": "abcdefgh"}, format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_tutor_invite_accept_rejects_expired_token():
    company = _company(suffix="ex1")
    invite = _create_invite_directly(company, email="ex1@tutor.test", raw_token="tk-ex")
    invite.expires_at = timezone.now() - timedelta(hours=1)
    invite.save(update_fields=["expires_at"])

    client = APIClient()
    response = client.post(
        ACCEPT_URL,
        {"token": "tk-ex", "password": "Strong-Pass-9"},
        format="json",
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    invite.refresh_from_db()
    assert invite.status == Invite.STATUS_EXPIRED


@pytest.mark.django_db
def test_tutor_invite_accept_cannot_be_used_twice():
    company = _company(suffix="dbl")
    _create_invite_directly(company, email="dbl@tutor.test", raw_token="tk-dbl")
    client = APIClient()
    first = client.post(
        ACCEPT_URL,
        {"token": "tk-dbl", "password": "Strong-Pass-9"},
        format="json",
    )
    assert first.status_code == status.HTTP_201_CREATED
    second = client.post(
        ACCEPT_URL,
        {"token": "tk-dbl", "password": "Strong-Pass-9"},
        format="json",
    )
    assert second.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_tutor_invite_accept_rejects_revoked():
    company = _company(suffix="rv2")
    invite = _create_invite_directly(company, email="rv2@tutor.test", raw_token="tk-rv")
    invite.status = Invite.STATUS_REVOKED
    invite.save(update_fields=["status"])

    client = APIClient()
    response = client.post(
        ACCEPT_URL,
        {"token": "tk-rv", "password": "Strong-Pass-9"},
        format="json",
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST


# ---------------------------------------------------------------------------
# Hardening — cross-company access via id forging
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_company_cannot_resend_or_revoke_other_company_invite():
    company_a = _company(suffix="hA")
    company_b = _company(suffix="hB")
    foreign = _create_invite_directly(company_b, email="foreign@tutor.test", raw_token="tk-fg")

    client = APIClient()
    client.force_authenticate(user=company_a.user)
    assert client.post(
        f"{INVITES_URL}{foreign.id}/resend/", format="json"
    ).status_code == status.HTTP_403_FORBIDDEN
    assert client.post(
        f"{INVITES_URL}{foreign.id}/revoke/", format="json"
    ).status_code == status.HTTP_403_FORBIDDEN
    assert client.get(f"{INVITES_URL}{foreign.id}/").status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_super_director_company_detail_includes_tutors_summary():
    company = _company(suffix="sdsummary")
    location = CompanyLocation.objects.create(company=company, name="Unidade SD")
    tutor_user = User.objects.create_user(
        username="sdsummary_tutor",
        email="sdsummary.tutor@company.test",
        first_name="Ana",
        last_name="Tutor",
        role="company_tutor",
        password="pass",
    )
    CompanyTutor.objects.create(
        user=tutor_user,
        company=company,
        default_location=location,
        phone="+351 911 111 111",
        position="Supervisora",
    )
    super_director = User.objects.create_user(
        username="sdsummary_super",
        email="sdsummary.super@escola.example",
        role="super_director",
        password="pass",
    )

    client = APIClient()
    client.force_authenticate(user=super_director)
    response = client.get(f"/api/companies/{company.uuid}/")

    assert response.status_code == status.HTTP_200_OK, response.content
    body = response.json()
    assert body["uses_tutors"] is True
    assert body["tutors_summary"][0]["email"] == "sdsummary.tutor@company.test"
    assert body["tutors_summary"][0]["phone"] == "+351 911 111 111"
    assert body["tutors_summary"][0]["position"] == "Supervisora"
    assert body["tutors_summary"][0]["default_location_name"] == "Unidade SD"


# ---------------------------------------------------------------------------
# Observability command
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_company_tutor_program_status_command_runs():
    _company(suffix="cmd")
    out = StringIO()
    call_command("company_tutor_program_status", stdout=out)
    output = out.getvalue()
    assert "Empresas" in output
    assert "Tutores" in output
    assert "Convites de tutor" in output
