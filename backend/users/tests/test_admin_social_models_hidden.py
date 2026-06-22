"""
Garante que os modelos sociais do allauth (sem utilidade operacional no SIGEE)
não são expostos no Django Admin, e que esconder o registo de admin não interfere
com o login Google real nem com a validação por convite.

Contexto: o login em uso é `GoogleIdTokenLogin` (`/dj-rest-auth/google/`), que
verifica o id_token Google diretamente e autoriza via modelos de convite. O
pipeline social do allauth (`SocialApp`/`SocialAccount`/`SocialToken`) não
participa nesse fluxo — ver `core/apps.SigeeAdminConfig`.
"""

from datetime import timedelta

import pytest
from django.contrib import admin
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from allauth.socialaccount.models import SocialApp, SocialAccount, SocialToken
from users.models import Invitation, StudentProfile, User


@pytest.fixture(autouse=True)
def escola_school_domain(monkeypatch):
    """Pin school-domain config to escola.example for this module."""
    monkeypatch.setenv("SIGEE_SCHOOL_EMAIL_DOMAIN", "escola.example")
    monkeypatch.setenv("SIGEE_STUDENT_EMAIL_TEMPLATE", "a{process_number}@escola.example")
    monkeypatch.setenv("SIGEE_STUDENT_EMAIL_REGEX", r"^a(?P<process_number>\d+)@escola.example$")
    monkeypatch.setenv("SIGEE_DIRECTOR_EMAIL_REGEX", r"^[a-z]+(?:\.[a-z]+)+@escola.example$")
    monkeypatch.setenv("SIGEE_TECHNICIAN_EMAIL_REGEX", r"^[a-z]+(?:-[a-z]+)+@escola.example$")
    monkeypatch.delenv("AUTH_ALLOWED_EMAIL_DOMAINS", raising=False)


class TestSocialModelsHiddenFromAdmin:
    @pytest.mark.parametrize("model", [SocialApp, SocialAccount, SocialToken])
    def test_social_model_not_registered_in_admin(self, model):
        assert model not in admin.site._registry, (
            f"{model.__name__} continua registado no admin; "
            "deveria ter sido removido por core.apps.SigeeAdminConfig"
        )


def _make_claims(email, email_verified=True):
    return {
        "email": email,
        "email_verified": email_verified,
        "hd": "escola.example",
        "given_name": "Test",
        "family_name": "User",
    }


@pytest.fixture
def mock_verify(monkeypatch):
    def _mock(claims):
        def inner(provider, token):
            return {"raw": claims}

        monkeypatch.setattr(
            "users.utils.external_auth.verify_external_id_token", inner
        )

    return _mock


@pytest.mark.django_db
class TestGoogleLoginUnaffectedByAdminChange:
    """Esconder os modelos do admin não pode quebrar o fluxo de autenticação."""

    def test_valid_invite_logs_in_and_creates_profile(self, mock_verify):
        invitation = Invitation.objects.create(
            email="student@escola.example",
            role="student",
            expires_at=timezone.now() + timedelta(days=7),
        )
        mock_verify(_make_claims(invitation.email))

        resp = APIClient().post(
            "/dj-rest-auth/google/", {"id_token": "fake"}, format="json"
        )

        assert resp.status_code == status.HTTP_200_OK
        user = User.objects.get(email=invitation.email)
        assert user.role == "student"
        assert StudentProfile.objects.filter(user=user).count() == 1

    def test_no_invite_blocks_new_school_user(self, mock_verify):
        mock_verify(_make_claims("newcomer@escola.example"))

        resp = APIClient().post(
            "/dj-rest-auth/google/", {"id_token": "fake"}, format="json"
        )

        assert resp.status_code == status.HTTP_403_FORBIDDEN
        assert not User.objects.filter(email="newcomer@escola.example").exists()

    def test_existing_school_user_relogs_without_invite(self, mock_verify):
        user = User.objects.create_user(
            username="existing", email="existing@escola.example", role="student"
        )
        mock_verify(_make_claims(user.email))

        resp = APIClient().post(
            "/dj-rest-auth/google/", {"id_token": "fake"}, format="json"
        )

        assert resp.status_code == status.HTTP_200_OK
