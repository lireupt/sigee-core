from __future__ import annotations

import os

from django.conf import settings

from core.institution.features import feature_enabled
from users.auth_providers.base import AuthProviderError
from users.auth_providers.google import GoogleAuthProvider
from users.auth_providers.ldap import LDAPAuthProvider
from users.auth_providers.local import LocalAuthProvider
from users.auth_providers.microsoft import MicrosoftAuthProvider


PROVIDER_REGISTRY = {
    GoogleAuthProvider.provider_name: GoogleAuthProvider,
    MicrosoftAuthProvider.provider_name: MicrosoftAuthProvider,
    LocalAuthProvider.provider_name: LocalAuthProvider,
    LDAPAuthProvider.provider_name: LDAPAuthProvider,
}

# Providers that require an explicit feature flag to be enabled.
# google has no gate — it is always available.
_PROVIDER_FEATURE_FLAGS: dict[str, str] = {
    "microsoft": "FEATURE_MICROSOFT_AUTH",
    "local": "FEATURE_LOCAL_AUTH",
    "ldap": "FEATURE_LDAP_AUTH",
}


def _configured_provider_name() -> str:
    return (os.environ.get("AUTH_PROVIDER") or getattr(settings, "AUTH_PROVIDER", "google")).strip().lower()


def get_auth_provider(provider_name: str | None = None):
    name = (provider_name or _configured_provider_name()).strip().lower()
    provider_class = PROVIDER_REGISTRY.get(name)
    if not provider_class:
        raise AuthProviderError(f"Unsupported auth provider: {name}")
    flag = _PROVIDER_FEATURE_FLAGS.get(name)
    if flag and not feature_enabled(flag):
        raise AuthProviderError(
            f"Auth provider '{name}' is not active. "
            f"Set {flag}=true to enable it (requires a full implementation first)."
        )
    return provider_class()


def get_active_auth_provider():
    return get_auth_provider()
