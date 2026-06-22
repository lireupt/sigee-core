from __future__ import annotations

from typing import Any, Mapping

from users.auth_providers.base import AuthCredentials, AuthIdentity, AuthProvider, AuthProviderError


class MicrosoftAuthProvider(AuthProvider):
    provider_name = "microsoft"

    def authenticate(self, credentials: AuthCredentials) -> AuthIdentity:
        raise AuthProviderError(
            "MicrosoftAuthProvider is not implemented. "
            "Enable FEATURE_MICROSOFT_AUTH and provide a full implementation before activating."
        )

    def normalize_identity(self, raw_identity: Mapping[str, Any]) -> AuthIdentity:
        raise NotImplementedError("MicrosoftAuthProvider.normalize_identity is not implemented.")
