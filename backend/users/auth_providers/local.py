from __future__ import annotations

from typing import Any, Mapping

from users.auth_providers.base import AuthCredentials, AuthIdentity, AuthProvider, AuthProviderError


class LocalAuthProvider(AuthProvider):
    provider_name = "local"

    def authenticate(self, credentials: AuthCredentials) -> AuthIdentity:
        raise AuthProviderError(
            "LocalAuthProvider is not implemented. "
            "Enable FEATURE_LOCAL_AUTH and provide a full implementation before activating."
        )

    def normalize_identity(self, raw_identity: Mapping[str, Any]) -> AuthIdentity:
        raise NotImplementedError("LocalAuthProvider.normalize_identity is not implemented.")
