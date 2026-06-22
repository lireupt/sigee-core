from __future__ import annotations

import os

from .config import get_school_email_domain


DEFAULT_AUTH_PROVIDER = "google"
SUPPORTED_AUTH_PROVIDERS = {"google", "microsoft", "ldap", "local"}


def get_auth_provider() -> str:
    provider = (os.environ.get("AUTH_PROVIDER") or DEFAULT_AUTH_PROVIDER).strip().lower()
    if provider not in SUPPORTED_AUTH_PROVIDERS:
        return DEFAULT_AUTH_PROVIDER
    return provider


def get_allowed_email_domains() -> list[str]:
    raw = os.environ.get("AUTH_ALLOWED_EMAIL_DOMAINS", "")
    domains = raw.split(",") if raw.strip() else [get_school_email_domain()]
    return [domain.strip().lower().removeprefix("@") for domain in domains if domain.strip()]


def email_domain(email: str) -> str:
    if not email or "@" not in email:
        return ""
    return email.rsplit("@", 1)[1].strip().lower()


def is_allowed_email_domain(email: str) -> bool:
    domain = email_domain(email)
    return bool(domain and domain in set(get_allowed_email_domains()))
