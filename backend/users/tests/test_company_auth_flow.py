import pytest
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient
from unittest.mock import patch
from django.utils import timezone
from datetime import timedelta
from django.test import override_settings

from tests.helpers.identifiers import valid_nif
from users.models import User, CompanyProfile, Invitation, InvitationCourse, Course, CompanyCourseScope, SchoolYear
from tests.helpers.api_errors import get_error


@pytest.mark.django_db
def test_company_self_registration_creates_pending_profile():
    client = APIClient()
    payload = {
        "email": "company@example.com",
        "password1": "StrongPass123!",
        "password2": "StrongPass123!",
        "nif": valid_nif(10),
        "legal_name": "Empresa Exemplo",
        "company_email": "company@example.com",
        "contact_name": "Ana Silva",
        "contact_email": "ana.silva@empresa.com",
    }
    resp = client.post("/companies/register/", payload, format="json")
    assert resp.status_code in (status.HTTP_201_CREATED, status.HTTP_200_OK)
    assert resp.data.get("message") == "Conta criada. Complete o onboarding após iniciar sessão."
    user = User.objects.get(email="company@example.com")
    assert user.role == "company"
    profile = CompanyProfile.objects.get(user=user)
    assert profile.status == CompanyProfile.STATUS_PENDING


@pytest.mark.django_db
def test_company_invite_accept_marks_accepted_and_creates_profile(xsrf_headers):
    inv = Invitation.objects.create(
        email="invited@company.com",
        role="company",
        expires_at=timezone.now() + timedelta(days=1),
    )
    # Existing user without profile
    user = User.objects.create_user(
        username="invited",
        email="invited@company.com",
        role="company",
        password="pass",
    )

    client = APIClient()
    # Validate
    r = client.get(f"/api/invitations/{inv.token}/")
    assert r.status_code == status.HTTP_200_OK
    # Store to session
    headers = xsrf_headers(client)
    r = client.post(f"/api/invitations/{inv.token}/store/", **headers)
    assert r.status_code == status.HTTP_200_OK
    # Accept
    resp = client.post(
        "/api/company-invites/accept/",
        {
            "nif": valid_nif(11),
            "nome_empresa": "ACME",
            "legal_name": "ACME",
            "company_email": "invited@company.com",
            "contact_name": "Ana Silva",
            "contact_email": "ana.silva@empresa.com",
        },
        format="json",
        **headers,
    )
    assert resp.status_code == status.HTTP_200_OK
    inv.refresh_from_db()
    assert inv.accepted is True
    assert CompanyProfile.objects.filter(user=user).exists()
    # Session token cleared
    assert client.session.get("invitation_token") is None
    assert "access" in resp.data and "refresh" in resp.data


@pytest.mark.django_db
@patch("users.utils.external_auth.verify_external_id_token")
def test_google_login_company_domain_blocked(mock_verify):
    mock_verify.return_value = {"raw": {"email": "comp@company.com", "email_verified": True, "hd": None}}
    client = APIClient()
    resp = client.post("/dj-rest-auth/google/", {"id_token": "fake"}, format="json")
    assert resp.status_code == status.HTTP_403_FORBIDDEN
    assert "Login Google exclusivo" in resp.data.get("detail", "")


@pytest.mark.django_db
@patch("users.utils.external_auth.verify_external_id_token")
def test_google_login_company_not_allowed_reason(mock_verify):
    # Email passes domain check but role company should be blocked
    User.objects.create_user(username="comp", email="comp@escola.example", role="company", password="pass")
    mock_verify.return_value = {"raw": {"email": "comp@escola.example", "email_verified": True, "hd": "escola.example"}}
    client = APIClient()
    resp = client.post("/dj-rest-auth/google/", {"id_token": "fake"}, format="json")
    assert resp.status_code == status.HTTP_403_FORBIDDEN
    assert "empresa" in resp.data.get("detail", "").lower()


@pytest.mark.django_db
@override_settings(LEGACY_INVITES_ENABLED=True)
def test_company_invite_conflict_existing_school_user(xsrf_headers):
    inv = Invitation.objects.create(
        email="school@escola.example",
        role="company",
        expires_at=timezone.now() + timedelta(days=1),
    )
    User.objects.create_user(username="school", email="school@escola.example", role="student", password="pass")

    client = APIClient()
    headers = xsrf_headers(client)
    client.post(f"/api/invitations/{inv.token}/store/", **headers)
    resp = client.post(
        "/api/company-invites/accept/",
        {
            "nif": valid_nif(12),
            "nome_empresa": "ACME",
            "legal_name": "ACME",
            "company_email": "invited@company.com",
            "contact_name": "Ana Silva",
            "contact_email": "ana.silva@empresa.com",
        },
        format="json",
        **headers,
    )
    assert resp.status_code == status.HTTP_409_CONFLICT
    assert get_error(resp).get("code") == "role_conflict"
    inv.refresh_from_db()
    assert inv.accepted is False


@pytest.mark.django_db
@override_settings(LEGACY_INVITES_ENABLED=True)
def test_company_invite_existing_company_is_idempotent(xsrf_headers):
    inv = Invitation.objects.create(
        email="comp@company.com",
        role="company",
        expires_at=timezone.now() + timedelta(days=1),
    )
    user = User.objects.create_user(username="comp", email="comp@company.com", role="company", password="pass")

    client = APIClient()
    headers = xsrf_headers(client)
    client.post(f"/api/invitations/{inv.token}/store/", **headers)
    resp = client.post(
        "/api/company-invites/accept/",
        {
            "nif": valid_nif(13),
            "nome_empresa": "ACME",
            "legal_name": "ACME",
            "company_email": "invited@company.com",
            "contact_name": "Ana Silva",
            "contact_email": "ana.silva@empresa.com",
        },
        format="json",
        **headers,
    )
    assert resp.status_code == status.HTTP_200_OK
    inv.refresh_from_db()
    assert inv.accepted is True
    assert CompanyProfile.objects.filter(user=user).exists()


@pytest.mark.django_db
@override_settings(LEGACY_INVITES_ENABLED=True)
def test_company_invitation_duplicate_email_returns_409():
    admin = User.objects.create_superuser(username="admin4", email="admin4@example.com", password="1234")
    SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-07-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="TIS", code="TIS")
    User.objects.create_user(username="existing", email="existing@company.com", password="pass", role="company")
    client = APIClient()
    client.force_authenticate(admin)
    resp = client.post(
        "/api/invitations/company/",
        {"email": "existing@company.com", "courses": [course.id]},
        format="json",
    )
    assert resp.status_code == status.HTTP_409_CONFLICT
    assert "Já existe uma conta com este email." in resp.data.get("detail", "")


@pytest.mark.django_db
@override_settings(LEGACY_INVITES_ENABLED=True)
def test_company_invitation_active_exists_returns_409():
    admin = User.objects.create_superuser(username="admin5", email="admin5@example.com", password="1234")
    SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-07-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="TIS", code="TIS")
    Invitation.objects.create(email="active@company.com", role="company")
    client = APIClient()
    client.force_authenticate(admin)
    resp = client.post(
        "/api/invitations/company/",
        {"email": "active@company.com", "courses": [course.id]},
        format="json",
    )
    assert resp.status_code == status.HTTP_409_CONFLICT
    assert "Já existe um convite ativo para este email." in resp.data.get("detail", "")


@pytest.mark.django_db
@override_settings(LEGACY_INVITES_ENABLED=True)
def test_company_invite_signup_without_invited_courses_succeeds():
    invite = Invitation.objects.create(
        email="invite-no-courses@example.com",
        role="company",
        target_role="company",
        expires_at=timezone.now() + timedelta(days=1),
    )
    client = APIClient()

    resp = client.post(
        "/api/companies/invite-signup/",
        {
            "invitation_token": str(invite.token),
            "nif": "123456782",
            "company_name": "Sem Cursos Lda",
            "password1": "Pass123!",
            "password2": "Pass123!",
            "legal_name": "Sem Cursos Lda",
            "company_email": "invite-no-courses@example.com",
            "contact_name": "Ana Silva",
            "contact_email": "ana.silva@empresa.com",
        },
        format="json",
    )

    assert resp.status_code == status.HTTP_201_CREATED
    user = User.objects.get(email="invite-no-courses@example.com")
    profile = CompanyProfile.objects.get(user=user)
    assert profile.status == CompanyProfile.STATUS_PENDING
    invite.refresh_from_db()
    assert invite.accepted is True


@pytest.mark.django_db
@override_settings(LEGACY_INVITES_ENABLED=True)
def test_company_invite_signup_stores_requested_courses_without_auto_approval():
    course = Course.objects.create(name="Informática", code="INF")
    invite = Invitation.objects.create(
        email="invite-requested@example.com",
        role="company",
        target_role="company",
        expires_at=timezone.now() + timedelta(days=1),
    )
    InvitationCourse.objects.create(invitation=invite, course=course)
    client = APIClient()

    resp = client.post(
        "/api/companies/invite-signup/",
        {
            "invitation_token": str(invite.token),
            "nif": "123456783",
            "company_name": "Preferências Lda",
            "password1": "Pass123!",
            "password2": "Pass123!",
            "legal_name": "Preferências Lda",
            "company_email": "invite-requested@example.com",
            "contact_name": "Ana Silva",
            "contact_email": "ana.silva@empresa.com",
            "requested_areas": "Software e suporte",
        },
        format="json",
    )

    assert resp.status_code == status.HTTP_201_CREATED
    profile = CompanyProfile.objects.get(company_email="invite-requested@example.com")
    assert profile.requested_course_ids == [course.id]
    assert profile.requested_areas == "Software e suporte"
    assert not CompanyCourseScope.objects.filter(company=profile, course=course).exists()
