from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping


class AuthProviderError(Exception):
    """Raised when provider authentication or identity validation fails."""


@dataclass(frozen=True)
class AuthCredentials:
    token: str
    raw_payload: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class AuthIdentity:
    provider: str
    provider_user_id: str
    email: str
    email_verified: bool
    name: str = ""
    first_name: str = ""
    last_name: str = ""
    picture: str = ""
    raw_claims: Mapping[str, Any] = field(default_factory=dict)


class AuthProvider:
    provider_name = ""

    def authenticate(self, credentials: AuthCredentials) -> AuthIdentity:
        raise NotImplementedError

    def normalize_identity(self, raw_identity: Mapping[str, Any]) -> AuthIdentity:
        raise NotImplementedError

    def validate_identity(self, identity: AuthIdentity) -> AuthIdentity:
        if not identity.email:
            raise AuthProviderError("Authenticated identity does not include an email.")
        if not identity.email_verified:
            raise AuthProviderError("Authenticated identity email is not verified.")
        return identity
