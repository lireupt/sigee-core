from __future__ import annotations

import os


DEFAULT_FEATURE_FLAGS = {
    "FEATURE_SUPER_DIRECTOR": True,
    "FEATURE_GOOGLE_WORKSPACE": True,
    "FEATURE_COMPANY_TUTOR_WORKFLOW": True,
    "FEATURE_DAILY_LOG_VALIDATION": True,
    "FEATURE_RETROACTIVE_CORRECTION": True,
    "FEATURE_LOCAL_AUTH": False,
    "FEATURE_MICROSOFT_AUTH": False,
    "FEATURE_LDAP_AUTH": False,
}

TRUE_VALUES = {"1", "true", "yes", "on"}
FALSE_VALUES = {"0", "false", "no", "off"}


def _normalize_feature_name(name: str) -> str:
    normalized = (name or "").strip().upper()
    if not normalized.startswith("FEATURE_"):
        normalized = f"FEATURE_{normalized}"
    return normalized


def feature_enabled(name: str, *, default: bool | None = None) -> bool:
    feature_name = _normalize_feature_name(name)
    fallback = DEFAULT_FEATURE_FLAGS.get(feature_name, False if default is None else default)
    raw = os.environ.get(feature_name)
    if raw is None:
        return bool(fallback)
    normalized = raw.strip().lower()
    if normalized in TRUE_VALUES:
        return True
    if normalized in FALSE_VALUES:
        return False
    return bool(fallback)
