from __future__ import annotations

from typing import Any, Mapping

from users.auth_providers.base import AuthCredentials, AuthIdentity, AuthProvider
from users.utils import external_auth


def _clean(value: Any) -> str:
    return str(value or "").strip()


def _claim(raw_identity: Mapping[str, Any], raw_claims: Mapping[str, Any], key: str):
    return raw_identity.get(key, raw_claims.get(key))


class GoogleAuthProvider(AuthProvider):
    provider_name = "google"

    def authenticate(self, credentials: AuthCredentials) -> AuthIdentity:
        raw_identity = external_auth.verify_external_id_token(self.provider_name, credentials.token)
        identity = self.normalize_identity(raw_identity)
        return self.validate_identity(identity)

    def validate_identity(self, identity: AuthIdentity) -> AuthIdentity:
        return identity

    def normalize_identity(self, raw_identity: Mapping[str, Any]) -> AuthIdentity:
        raw_claims = raw_identity.get("raw") or raw_identity
        if not isinstance(raw_claims, Mapping):
            raw_claims = {}

        email = _clean(_claim(raw_identity, raw_claims, "email")).lower()
        first_name = _clean(raw_claims.get("given_name"))
        last_name = _clean(raw_claims.get("family_name"))
        name = _clean(raw_claims.get("name")) or " ".join(
            part for part in [first_name, last_name] if part
        )
        provider_user_id = _clean(raw_claims.get("sub")) or email

        return AuthIdentity(
            provider=self.provider_name,
            provider_user_id=provider_user_id,
            email=email,
            email_verified=bool(_claim(raw_identity, raw_claims, "email_verified")),
            name=name,
            first_name=first_name,
            last_name=last_name,
            picture=_clean(raw_claims.get("picture")),
            raw_claims=raw_claims,
        )
