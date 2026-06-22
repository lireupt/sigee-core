import pytest
from rest_framework import status
from rest_framework.test import APIClient

from users.auth_providers import AuthCredentials, AuthProviderError
from users.auth_providers.google import GoogleAuthProvider
from users.auth_providers.ldap import LDAPAuthProvider
from users.auth_providers.local import LocalAuthProvider
from users.auth_providers.microsoft import MicrosoftAuthProvider
from users.auth_providers.registry import get_active_auth_provider, get_auth_provider
from users.models import User


@pytest.fixture(autouse=True)
def escola_school_domain(monkeypatch):
    """Pin school-domain config to escola.example for this module."""
    monkeypatch.setenv("SIGEE_SCHOOL_EMAIL_DOMAIN", "escola.example")
    monkeypatch.setenv("SIGEE_STUDENT_EMAIL_TEMPLATE", "a{process_number}@escola.example")
    monkeypatch.setenv("SIGEE_STUDENT_EMAIL_REGEX", r"^a(?P<process_number>\d+)@escola.example$")
    monkeypatch.setenv("SIGEE_DIRECTOR_EMAIL_REGEX", r"^[a-z]+(?:\.[a-z]+)+@escola.example$")
    monkeypatch.setenv("SIGEE_TECHNICIAN_EMAIL_REGEX", r"^[a-z]+(?:-[a-z]+)+@escola.example$")
    monkeypatch.delenv("AUTH_ALLOWED_EMAIL_DOMAINS", raising=False)


# ---------------------------------------------------------------------------
# Registry — Google (always active)
# ---------------------------------------------------------------------------

def test_registry_returns_google_provider_by_default(monkeypatch):
    monkeypatch.delenv("AUTH_PROVIDER", raising=False)

    provider = get_active_auth_provider()

    assert isinstance(provider, GoogleAuthProvider)
    assert provider.provider_name == "google"


def test_registry_returns_google_provider_when_configured(monkeypatch):
    monkeypatch.setenv("AUTH_PROVIDER", "google")

    provider = get_active_auth_provider()

    assert isinstance(provider, GoogleAuthProvider)


def test_registry_rejects_truly_unknown_provider():
    with pytest.raises(AuthProviderError, match="Unsupported auth provider: saml"):
        get_auth_provider("saml")


# ---------------------------------------------------------------------------
# Registry — gated providers (disabled by default)
# ---------------------------------------------------------------------------

def test_registry_blocks_microsoft_when_feature_flag_disabled(monkeypatch):
    monkeypatch.setenv("AUTH_PROVIDER", "microsoft")
    monkeypatch.delenv("FEATURE_MICROSOFT_AUTH", raising=False)

    with pytest.raises(AuthProviderError, match="'microsoft' is not active"):
        get_active_auth_provider()


def test_registry_blocks_local_when_feature_flag_disabled(monkeypatch):
    monkeypatch.setenv("AUTH_PROVIDER", "local")
    monkeypatch.delenv("FEATURE_LOCAL_AUTH", raising=False)

    with pytest.raises(AuthProviderError, match="'local' is not active"):
        get_active_auth_provider()


def test_registry_blocks_ldap_when_feature_flag_disabled(monkeypatch):
    monkeypatch.setenv("AUTH_PROVIDER", "ldap")
    monkeypatch.delenv("FEATURE_LDAP_AUTH", raising=False)

    with pytest.raises(AuthProviderError, match="'ldap' is not active"):
        get_active_auth_provider()


def test_registry_blocks_microsoft_via_explicit_call(monkeypatch):
    monkeypatch.delenv("FEATURE_MICROSOFT_AUTH", raising=False)

    with pytest.raises(AuthProviderError, match="'microsoft' is not active"):
        get_auth_provider("microsoft")


def test_registry_blocks_local_via_explicit_call(monkeypatch):
    monkeypatch.delenv("FEATURE_LOCAL_AUTH", raising=False)

    with pytest.raises(AuthProviderError, match="'local' is not active"):
        get_auth_provider("local")


def test_registry_blocks_ldap_via_explicit_call(monkeypatch):
    monkeypatch.delenv("FEATURE_LDAP_AUTH", raising=False)

    with pytest.raises(AuthProviderError, match="'ldap' is not active"):
        get_auth_provider("ldap")


def test_registry_error_includes_flag_name_for_microsoft(monkeypatch):
    monkeypatch.delenv("FEATURE_MICROSOFT_AUTH", raising=False)

    with pytest.raises(AuthProviderError, match="FEATURE_MICROSOFT_AUTH"):
        get_auth_provider("microsoft")


def test_registry_error_includes_flag_name_for_local(monkeypatch):
    monkeypatch.delenv("FEATURE_LOCAL_AUTH", raising=False)

    with pytest.raises(AuthProviderError, match="FEATURE_LOCAL_AUTH"):
        get_auth_provider("local")


def test_registry_error_includes_flag_name_for_ldap(monkeypatch):
    monkeypatch.delenv("FEATURE_LDAP_AUTH", raising=False)

    with pytest.raises(AuthProviderError, match="FEATURE_LDAP_AUTH"):
        get_auth_provider("ldap")


# ---------------------------------------------------------------------------
# Stub providers — classes exist and have correct provider_name
# ---------------------------------------------------------------------------

def test_stub_providers_exist_as_importable_classes():
    assert MicrosoftAuthProvider.provider_name == "microsoft"
    assert LocalAuthProvider.provider_name == "local"
    assert LDAPAuthProvider.provider_name == "ldap"


# ---------------------------------------------------------------------------
# Stub providers — authenticate() fails explicitly, never touches DB
# ---------------------------------------------------------------------------

def test_microsoft_stub_authenticate_raises_auth_provider_error():
    with pytest.raises(AuthProviderError, match="MicrosoftAuthProvider is not implemented"):
        MicrosoftAuthProvider().authenticate(AuthCredentials(token="any"))


def test_local_stub_authenticate_raises_auth_provider_error():
    with pytest.raises(AuthProviderError, match="LocalAuthProvider is not implemented"):
        LocalAuthProvider().authenticate(AuthCredentials(token="any"))


def test_ldap_stub_authenticate_raises_auth_provider_error():
    with pytest.raises(AuthProviderError, match="LDAPAuthProvider is not implemented"):
        LDAPAuthProvider().authenticate(AuthCredentials(token="any"))


def test_stub_providers_do_not_require_db_access():
    """Stubs must fail before any DB call — no @django_db marker needed here."""
    for cls in (MicrosoftAuthProvider, LocalAuthProvider, LDAPAuthProvider):
        with pytest.raises(AuthProviderError):
            cls().authenticate(AuthCredentials(token="any"))


# ---------------------------------------------------------------------------
# Feature flag — provider returns instance when flag is active
# ---------------------------------------------------------------------------

def test_registry_returns_microsoft_stub_when_feature_flag_enabled(monkeypatch):
    monkeypatch.setenv("FEATURE_MICROSOFT_AUTH", "true")

    provider = get_auth_provider("microsoft")

    assert isinstance(provider, MicrosoftAuthProvider)


def test_registry_returns_local_stub_when_feature_flag_enabled(monkeypatch):
    monkeypatch.setenv("FEATURE_LOCAL_AUTH", "true")

    provider = get_auth_provider("local")

    assert isinstance(provider, LocalAuthProvider)


def test_registry_returns_ldap_stub_when_feature_flag_enabled(monkeypatch):
    monkeypatch.setenv("FEATURE_LDAP_AUTH", "true")

    provider = get_auth_provider("ldap")

    assert isinstance(provider, LDAPAuthProvider)


# ---------------------------------------------------------------------------
# GoogleAuthProvider — existing behaviour unchanged
# ---------------------------------------------------------------------------

def test_google_provider_authenticate_uses_current_google_token_verifier(monkeypatch):
    calls = []

    def fake_verify(provider, token):
        calls.append((provider, token))
        return {
            "email": "User@ESCOLA.EXAMPLE",
            "email_verified": True,
            "raw": {
                "sub": "google-sub-123",
                "email": "User@ESCOLA.EXAMPLE",
                "email_verified": True,
                "name": "Test User",
                "given_name": "Test",
                "family_name": "User",
                "picture": "https://profiles.example/test.png",
                "hd": "escola.example",
            },
        }

    monkeypatch.setattr("users.auth_providers.google.external_auth.verify_external_id_token", fake_verify)

    identity = GoogleAuthProvider().authenticate(AuthCredentials(token="id-token"))

    assert calls == [("google", "id-token")]
    assert identity.provider == "google"
    assert identity.provider_user_id == "google-sub-123"
    assert identity.email == "user@escola.example"
    assert identity.email_verified is True
    assert identity.name == "Test User"
    assert identity.first_name == "Test"
    assert identity.last_name == "User"
    assert identity.picture == "https://profiles.example/test.png"
    assert identity.raw_claims["hd"] == "escola.example"


def test_google_provider_normalizes_identity_from_current_verifier_payload():
    raw_claims = {
        "email": " Student@ESCOLA.EXAMPLE ",
        "email_verified": True,
        "given_name": "Student",
        "family_name": "Example",
        "picture": "https://profiles.example/student.png",
    }

    identity = GoogleAuthProvider().normalize_identity(
        {
            "email": raw_claims["email"],
            "email_verified": raw_claims["email_verified"],
            "raw": raw_claims,
        }
    )

    assert identity.provider == "google"
    assert identity.provider_user_id == "student@escola.example"
    assert identity.email == "student@escola.example"
    assert identity.name == "Student Example"
    assert identity.first_name == "Student"
    assert identity.last_name == "Example"
    assert identity.picture == "https://profiles.example/student.png"
    assert identity.raw_claims is raw_claims


@pytest.mark.django_db
def test_google_endpoint_uses_google_auth_provider_and_keeps_response_contract(monkeypatch):
    original_authenticate = GoogleAuthProvider.authenticate
    calls = []

    def record_provider_use(self, credentials):
        calls.append((self.provider_name, credentials.token))
        return original_authenticate(self, credentials)

    def fake_verify(_provider, _token):
        return {
            "raw": {
                "email": "existing@escola.example",
                "email_verified": True,
                "given_name": "Existing",
                "family_name": "User",
            }
        }

    monkeypatch.setattr(GoogleAuthProvider, "authenticate", record_provider_use)
    monkeypatch.setattr("users.utils.external_auth.verify_external_id_token", fake_verify)
    User.objects.create_user(username="existing", email="existing@escola.example", role="student")

    response = APIClient().post(
        "/dj-rest-auth/google/",
        {"id_token": "fake-token"},
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    assert calls == [("google", "fake-token")]
    assert response.data["user"]["email"] == "existing@escola.example"
    assert response.data["user"]["role"] == "student"
    assert response.data["user"]["effective_role"] == "student"
    assert "access" in response.data
    assert "refresh" in response.data
    assert "refresh_token" in response.cookies
