from __future__ import annotations

from typing import Any, Mapping

from users.auth_providers.base import AuthCredentials, AuthIdentity, AuthProvider, AuthProviderError


class LDAPAuthProvider(AuthProvider):
    provider_name = "ldap"

    def authenticate(self, credentials: AuthCredentials) -> AuthIdentity:
        raise AuthProviderError(
            "LDAPAuthProvider is not implemented. "
            "Enable FEATURE_LDAP_AUTH and provide a full implementation before activating."
        )

    def normalize_identity(self, raw_identity: Mapping[str, Any]) -> AuthIdentity:
        raise NotImplementedError("LDAPAuthProvider.normalize_identity is not implemented.")
