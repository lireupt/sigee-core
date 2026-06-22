from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from core.institution.auth import get_auth_provider
from users.models import (
    Invitation,
    StudentInvitationData,
    StudentProfile,
    StudentDetails,
    DirectorProfile,
    DirectorCourse,
    SchoolResponsibility,
    User,
    Invite,
    InviteCourse,
    Course,
)
from users.utils.student_identifiers import normalize_student_display_name


def make_id_token_claims(email, email_verified=True, hd="escola.example"):
    return {
        "email": email,
        "email_verified": email_verified,
        "hd": hd,
        "given_name": "Test",
        "family_name": "User",
        "picture": "https://profiles.example/avatar.png",
    }


def make_student_prefixed_claims(email):
    return {
        "email": email,
        "email_verified": True,
        "hd": "escola.example",
        "name": "a10555 Soraia Rafaela Louzeiro Manuel",
        "given_name": "a10555 Soraia",
        "family_name": "Rafaela Louzeiro Manuel",
    }


@pytest.fixture(autouse=True)
def escola_school_domain(monkeypatch):
    """Pin all school-domain config to escola.example for this module.

    Tests here use @escola.example emails and rely on the domain check passing.
    Without this fixture, tests would break if the package defaults change.
    """
    monkeypatch.setenv("SIGEE_SCHOOL_EMAIL_DOMAIN", "escola.example")
    monkeypatch.setenv("SIGEE_STUDENT_EMAIL_TEMPLATE", "a{process_number}@escola.example")
    monkeypatch.setenv("SIGEE_STUDENT_EMAIL_REGEX", r"^a(?P<process_number>\d+)@escola.example$")
    monkeypatch.setenv("SIGEE_DIRECTOR_EMAIL_REGEX", r"^[a-z]+(?:\.[a-z]+)+@escola.example$")
    monkeypatch.setenv("SIGEE_TECHNICIAN_EMAIL_REGEX", r"^[a-z]+(?:-[a-z]+)+@escola.example$")
    monkeypatch.delenv("AUTH_ALLOWED_EMAIL_DOMAINS", raising=False)


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def future_invitation():
    return Invitation.objects.create(
        email="student@escola.example",
        role="student",
        expires_at=timezone.now() + timedelta(days=7),
    )


@pytest.fixture
def mock_verify(monkeypatch):
    def _mock(claims):
        def inner(provider, token):
            return {"raw": claims}

        monkeypatch.setattr("users.utils.external_auth.verify_external_id_token", inner)

    return _mock


@pytest.mark.django_db
def test_invitation_validate_success(api_client, future_invitation):
    resp = api_client.get(f"/api/invitations/{future_invitation.token}/")
    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["email"] == future_invitation.email
    assert resp.data["role"] == future_invitation.role


@pytest.mark.django_db
def test_invitation_store_sets_session(api_client, future_invitation, xsrf_headers):
    headers = xsrf_headers(api_client)
    resp = api_client.post(f"/api/invitations/{future_invitation.token}/store/", **headers)
    assert resp.status_code == status.HTTP_200_OK
    session = api_client.session
    assert session.get("invitation_token") == str(future_invitation.token)


@pytest.mark.django_db
def test_first_time_onboarding_creates_user_and_profiles(
    api_client, future_invitation, mock_verify
):
    StudentInvitationData.objects.create(
        invitation=future_invitation,
        full_name="Aluno Teste",
        student_number="12345",
        nif="123456789",
    )
    mock_verify(make_id_token_claims(future_invitation.email))

    resp = api_client.post(
        "/dj-rest-auth/google/",
        {"id_token": "fake-token"},
        format="json",
    )
    assert resp.status_code == status.HTTP_200_OK

    user = User.objects.get(email=future_invitation.email)
    assert user.role == "student"
    assert StudentProfile.objects.filter(user=user).count() == 1
    assert StudentDetails.objects.filter(profile__user=user).count() == 1

    future_invitation.refresh_from_db()
    assert future_invitation.accepted is True


@pytest.mark.django_db
def test_relogin_without_invite_allowed_for_school_user(mock_verify):
    user = User.objects.create_user(
        username="existing",
        email="existing@escola.example",
        role="student",
    )
    client = APIClient()
    mock_verify(make_id_token_claims(user.email))

    resp = client.post(
        "/dj-rest-auth/google/",
        {"id_token": "fake-token"},
        format="json",
    )
    assert resp.status_code == status.HTTP_200_OK
    user.refresh_from_db()
    assert user.role == "student"
    assert "refresh_token" in resp.cookies
    assert "XSRF-TOKEN" in resp.cookies


@pytest.mark.django_db
def test_google_login_golden_response_for_institutional_student_with_google_provider(monkeypatch, mock_verify):
    monkeypatch.setenv("AUTH_PROVIDER", "google")
    monkeypatch.setenv("AUTH_ALLOWED_EMAIL_DOMAINS", "escola.example")
    client = APIClient()
    email = "a24680@escola.example"
    mock_verify(make_id_token_claims(email))

    resp = client.post(
        "/dj-rest-auth/google/",
        {"id_token": "fake-token"},
        format="json",
    )

    assert resp.status_code == status.HTTP_200_OK
    assert get_auth_provider() == "google"
    assert set(resp.data.keys()) == {"refresh", "access", "user"}
    assert isinstance(resp.data["access"], str) and resp.data["access"]
    assert isinstance(resp.data["refresh"], str) and resp.data["refresh"]
    assert "refresh_token" in resp.cookies
    assert resp.cookies["refresh_token"]["path"] == "/api/auth/refresh/"
    assert resp.cookies["refresh_token"]["httponly"] is True
    assert "XSRF-TOKEN" in resp.cookies
    assert resp.cookies["XSRF-TOKEN"]["path"] == "/"

    user_payload = resp.data["user"]
    assert set(user_payload.keys()) == {
        "id",
        "email",
        "role",
        "effective_role",
        "is_superuser",
        "first_name",
        "last_name",
        "picture",
    }
    assert user_payload["email"] == email
    assert user_payload["role"] == "student"
    assert user_payload["effective_role"] == "student"
    assert user_payload["is_superuser"] is False
    assert user_payload["first_name"] == "Test"
    assert user_payload["last_name"] == "User"
    assert user_payload["picture"] == "https://profiles.example/avatar.png"

    user = User.objects.get(email=email)
    profile = StudentProfile.objects.get(user=user)
    assert profile.student_number == "24680"

    me = client.get("/api/me/", HTTP_AUTHORIZATION=f"Bearer {resp.data['access']}")
    assert me.status_code == status.HTTP_200_OK
    for field in [
        "id",
        "email",
        "role",
        "effective_role",
        "is_superuser",
        "first_name",
        "last_name",
        "full_name",
        "picture",
        "identity_type",
        "available_responsibilities",
        "allowed_contexts",
        "preferred_staff_context",
        "active_context",
        "context_scope_summary",
        "director_operational_state",
        "has_pending_required_consents",
        "pending_required_consents",
        "requires_consent_modal",
        "can_access_operational_area",
    ]:
        assert field in me.data


@pytest.mark.django_db
def test_google_login_currently_allows_matching_email_when_hd_claim_differs(monkeypatch, mock_verify):
    monkeypatch.setenv("AUTH_ALLOWED_EMAIL_DOMAINS", "escola.example")
    client = APIClient()
    email = "a13579@escola.example"
    mock_verify(make_id_token_claims(email, hd="other-workspace.example"))

    resp = client.post(
        "/dj-rest-auth/google/",
        {"id_token": "fake-token"},
        format="json",
    )

    assert resp.status_code == status.HTTP_200_OK
    assert User.objects.filter(email=email, role="student").exists()


@pytest.mark.django_db
def test_google_relogin_does_not_recreate_existing_student_profile(mock_verify):
    user = User.objects.create_user(
        username="existing_profile",
        email="existing.profile@escola.example",
        role="student",
    )
    profile = StudentProfile.objects.create(user=user, student_number="54321")
    client = APIClient()
    mock_verify(make_id_token_claims(user.email))

    first = client.post("/dj-rest-auth/google/", {"id_token": "fake-token"}, format="json")
    second = client.post("/dj-rest-auth/google/", {"id_token": "fake-token"}, format="json")

    assert first.status_code == status.HTTP_200_OK
    assert second.status_code == status.HTTP_200_OK
    assert StudentProfile.objects.filter(user=user).count() == 1
    profile.refresh_from_db()
    assert profile.student_number == "54321"


@pytest.mark.django_db
def test_google_student_name_prefix_is_removed(mock_verify):
    user = User.objects.create_user(
        username="a10555",
        email="a10555@escola.example",
        role="student",
        first_name="a10555",
        last_name="Soraia Rafaela Louzeiro Manuel",
    )
    StudentProfile.objects.create(user=user, student_number="10555")
    client = APIClient()
    mock_verify(make_student_prefixed_claims(user.email))

    resp = client.post(
        "/dj-rest-auth/google/",
        {"id_token": "fake-token"},
        format="json",
    )

    assert resp.status_code == status.HTTP_200_OK
    user.refresh_from_db()
    assert user.get_full_name() == "Soraia Rafaela Louzeiro Manuel"


def test_student_name_without_matching_prefix_is_unchanged():
    assert normalize_student_display_name(
        "Ana a10555 Silva",
        email="a10555@escola.example",
        process_number="10555",
    ) == "Ana a10555 Silva"


@pytest.mark.parametrize(
    ("raw_name", "expected"),
    [
        ("a10555 Soraia Rafaela", "Soraia Rafaela"),
        ("10555 Soraia Rafaela", "Soraia Rafaela"),
        ("A10555 Soraia Rafaela", "Soraia Rafaela"),
        ("Soraia Rafaela", "Soraia Rafaela"),
    ],
)
def test_student_name_normalization_variants(raw_name, expected):
    assert normalize_student_display_name(
        raw_name,
        email="a10555@escola.example",
        process_number="10555",
    ) == expected


def test_student_name_normalization_infers_process_from_email():
    assert normalize_student_display_name("10555 Soraia Rafaela", email="a10555@escola.example") == "Soraia Rafaela"


@pytest.mark.django_db
def test_google_login_returns_role_payload(mock_verify):
    user = User.objects.create_user(
        username="director1",
        email="director@escola.example",
        role="director",
    )
    client = APIClient()
    mock_verify(make_id_token_claims(user.email))

    resp = client.post(
        "/dj-rest-auth/google/",
        {"id_token": "fake-token"},
        format="json",
    )
    assert resp.status_code == status.HTTP_200_OK
    assert resp.data.get("user", {}).get("role") == "director"


@pytest.mark.django_db
def test_v2_director_invite_allows_google_login(mock_verify):
    course = Course.objects.create(name="TIS", code="TIS")
    invite = Invite.objects.create(
        email="dirnew@escola.example",
        role="course_director",
        target_role="course_director",
        status=Invite.STATUS_PENDING,
        token_hash=Invite.hash_token("tok-dir"),
        expires_at=timezone.now() + timedelta(days=7),
    )
    InviteCourse.objects.create(invite=invite, course=course)
    client = APIClient()
    mock_verify(make_id_token_claims(invite.email))

    resp = client.post(
        "/dj-rest-auth/google/",
        {"id_token": "fake-token"},
        format="json",
    )
    assert resp.status_code == status.HTTP_200_OK
    user = User.objects.get(email=invite.email)
    assert user.role == "director"
    assert DirectorProfile.objects.filter(user=user).exists()
    assert SchoolResponsibility.objects.filter(
        user=user,
        responsibility=SchoolResponsibility.RESPONSIBILITY_DIRECTOR,
        is_active=True,
    ).exists()
    assert DirectorCourse.objects.filter(director__user=user, course=course).exists()
    invite.refresh_from_db()
    assert invite.status == Invite.STATUS_ACCEPTED


@pytest.mark.django_db
def test_v2_director_invite_without_courses_creates_available_director(mock_verify):
    invite = Invite.objects.create(
        email="super.demo@escola.example",
        role="course_director",
        target_role="course_director",
        status=Invite.STATUS_PENDING,
        token_hash=Invite.hash_token("tok-super-demo"),
        expires_at=timezone.now() + timedelta(days=7),
    )
    client = APIClient()
    mock_verify(make_id_token_claims(invite.email))

    resp = client.post(
        "/dj-rest-auth/google/",
        {"id_token": "fake-token"},
        format="json",
    )

    assert resp.status_code == status.HTTP_200_OK
    user = User.objects.get(email=invite.email)
    profile = DirectorProfile.objects.get(user=user)
    assert user.is_active is True
    assert user.role == "director"
    assert profile.is_active is True
    assert SchoolResponsibility.objects.filter(
        user=user,
        responsibility=SchoolResponsibility.RESPONSIBILITY_DIRECTOR,
        is_active=True,
    ).exists()
    assert not DirectorCourse.objects.filter(director=profile).exists()
    assert not InviteCourse.objects.filter(invite=invite).exists()
    invite.refresh_from_db()
    assert invite.status == Invite.STATUS_ACCEPTED
    assert invite.accepted_by == user


@pytest.mark.django_db
def test_v2_staff_invite_emits_audit_log(mock_verify, caplog):
    course = Course.objects.create(name="TIS", code="TIS")
    invite = Invite.objects.create(
        email="tecnico@escola.example",
        role="staff_technician",
        target_role="staff_technician",
        status=Invite.STATUS_PENDING,
        token_hash=Invite.hash_token("tok-tech"),
        expires_at=timezone.now() + timedelta(days=7),
    )
    InviteCourse.objects.create(invite=invite, course=course)
    client = APIClient()
    mock_verify(make_id_token_claims(invite.email))

    with caplog.at_level("INFO"):
        resp = client.post(
            "/dj-rest-auth/google/",
            {"id_token": "fake-token"},
            format="json",
        )
    assert resp.status_code == status.HTTP_200_OK
    audit_logs = [record for record in caplog.records if record.msg == "v2_staff_invite_accepted_on_login"]
    assert audit_logs


@pytest.mark.django_db
def test_superuser_can_login_without_invite_even_with_company_role(mock_verify):
    user = User.objects.create_superuser(
        username="admin",
        email="admin@escola.example",
        password="pass",
    )
    user.role = "company"
    user.save(update_fields=["role"])
    client = APIClient()
    mock_verify(make_id_token_claims(user.email))

    resp = client.post(
        "/dj-rest-auth/google/",
        {"id_token": "fake-token"},
        format="json",
    )
    assert resp.status_code == status.HTTP_200_OK
    assert resp.data.get("user", {}).get("effective_role") == "company"
    assert resp.data.get("user", {}).get("is_superuser") is True


@pytest.mark.django_db
def test_relogin_company_user_blocked(mock_verify):
    user = User.objects.create_user(
        username="existing",
        email="existing@escola.example",
        role="company",
    )
    client = APIClient()
    mock_verify(make_id_token_claims(user.email))

    resp = client.post(
        "/dj-rest-auth/google/",
        {"id_token": "fake-token"},
        format="json",
    )
    assert resp.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_email_mismatch_fails_and_does_not_create_user(api_client, future_invitation, mock_verify):
    mock_verify(make_id_token_claims("other@escola.example"))

    resp = api_client.post(
        "/dj-rest-auth/google/",
        {"id_token": "fake-token"},
        format="json",
    )
    assert resp.status_code == status.HTTP_403_FORBIDDEN
    assert not User.objects.filter(email="other@escola.example").exists()


@pytest.mark.django_db
@pytest.mark.parametrize(
    "field,setter",
    [
        ("expires_at", lambda inv: setattr(inv, "expires_at", timezone.now() - timedelta(hours=1))),
        ("revoked_at", lambda inv: setattr(inv, "revoked_at", timezone.now())),
        ("accepted", lambda inv: setattr(inv, "accepted", True)),
    ],
)
def test_invalid_invites_return_410(api_client, future_invitation, field, setter):
    setter(future_invitation)
    future_invitation.save()

    resp = api_client.get(f"/api/invitations/{future_invitation.token}/")
    assert resp.status_code == status.HTTP_410_GONE


@pytest.mark.django_db
def test_second_accept_does_not_duplicate_profiles(api_client, future_invitation, mock_verify, xsrf_headers):
    StudentInvitationData.objects.create(
        invitation=future_invitation,
        full_name="Aluno Teste",
        student_number="12345",
        nif="123456789",
    )
    mock_verify(make_id_token_claims(future_invitation.email))
    headers = xsrf_headers(api_client)
    api_client.post(f"/api/invitations/{future_invitation.token}/store/", **headers)
    api_client.post("/dj-rest-auth/google/", {"id_token": "fake-token"}, format="json")

    # prepare a new session but same invite (already accepted)
    client2 = APIClient()
    headers2 = xsrf_headers(client2)
    client2.post(f"/api/invitations/{future_invitation.token}/store/", **headers2)
    mock_verify(make_id_token_claims(future_invitation.email))
    resp = client2.post("/dj-rest-auth/google/", {"id_token": "fake-token"}, format="json")
    assert resp.status_code in (status.HTTP_200_OK, status.HTTP_410_GONE)

    user = User.objects.get(email=future_invitation.email)
    assert StudentProfile.objects.filter(user=user).count() == 1
    assert StudentDetails.objects.filter(profile__user=user).count() == 1
