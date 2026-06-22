from typing import Dict, Any

from django.conf import settings
from google.oauth2 import id_token as google_id_token
from google.auth.transport import requests as google_requests


class ExternalAuthError(Exception):
    pass


_GOOGLE_ISSUERS = {"accounts.google.com", "https://accounts.google.com"}


def _verify_google_id_token(token: str) -> Dict[str, Any]:
    audience = getattr(settings, "GOOGLE_CLIENT_ID", None)
    if not audience:
        raise ExternalAuthError("Google client ID not configured")

    try:
        claims = google_id_token.verify_oauth2_token(
            token,
            google_requests.Request(),
            audience=audience,
        )
    except Exception as exc:
        raise ExternalAuthError("Invalid Google ID token") from exc

    issuer = claims.get("iss")
    if issuer not in _GOOGLE_ISSUERS:
        raise ExternalAuthError("Invalid Google ID token")

    return claims


def verify_external_id_token(provider: str, token: str) -> Dict[str, Any]:
    """
    Provider-agnostic token verification.
    Currently supports only Google; can be extended for Microsoft, etc.
    Returns minimal claims used by the app (email, email_verified, hd, raw claims).
    """
    provider = provider.lower()
    if provider == "google":
        claims = _verify_google_id_token(token)
        return {
            "email": claims.get("email"),
            "email_verified": claims.get("email_verified"),
            "hd": claims.get("hd"),
            "raw": claims,
        }
    raise ExternalAuthError(f"Unsupported provider: {provider}")
