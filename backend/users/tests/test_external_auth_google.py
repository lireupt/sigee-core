import pytest
from django.test import override_settings

from users.utils import external_auth
from users.utils.external_auth import ExternalAuthError


@override_settings(GOOGLE_CLIENT_ID="client-123")
def test_google_id_token_valid_audience(monkeypatch):
    def fake_verify(token, request, audience=None):
        assert token == "token"
        assert audience == "client-123"
        return {
            "email": "user@escola.example",
            "email_verified": True,
            "hd": "escola.example",
            "iss": "accounts.google.com",
        }

    monkeypatch.setattr(external_auth.google_id_token, "verify_oauth2_token", fake_verify)

    claims = external_auth.verify_external_id_token("google", "token")

    assert claims["email"] == "user@escola.example"
    assert claims["email_verified"] is True
    assert claims["hd"] == "escola.example"
    assert claims["raw"]["iss"] == "accounts.google.com"


@override_settings(GOOGLE_CLIENT_ID="client-123")
def test_google_id_token_rejects_audience_mismatch(monkeypatch):
    def fake_verify(_token, _request, audience=None):
        raise ValueError(f"bad audience: {audience}")

    monkeypatch.setattr(external_auth.google_id_token, "verify_oauth2_token", fake_verify)

    with pytest.raises(ExternalAuthError) as exc:
        external_auth.verify_external_id_token("google", "super-secret-token")

    assert "super-secret-token" not in str(exc.value)


@override_settings(GOOGLE_CLIENT_ID="client-123")
def test_google_id_token_rejects_issuer_mismatch(monkeypatch):
    def fake_verify(_token, _request, audience=None):
        assert audience == "client-123"
        return {
            "email": "user@escola.example",
            "email_verified": True,
            "hd": "escola.example",
            "iss": "https://evil.example.com",
        }

    monkeypatch.setattr(external_auth.google_id_token, "verify_oauth2_token", fake_verify)

    raw_token = "raw-token-SECRET-123"
    with pytest.raises(ExternalAuthError) as exc:
        external_auth.verify_external_id_token("google", raw_token)

    assert raw_token not in str(exc.value)
