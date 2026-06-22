from __future__ import annotations

from dataclasses import dataclass
from dataclasses import replace
import os
import re


DEFAULT_PRODUCT_NAME = "SIGEE"
DEFAULT_PLATFORM_NAME = "SIGEE"
DEFAULT_INSTITUTION_NAME = "Escola de Demonstração"
DEFAULT_INSTITUTION_SHORT_NAME = "DEMO"
DEFAULT_SCHOOL_EMAIL_DOMAIN = "escola.example"
DEFAULT_PUBLIC_DOMAIN = ""
DEFAULT_COUNTRY = "PT"
DEFAULT_LANGUAGE = "pt-PT"
DEFAULT_TIMEZONE = "Europe/Lisbon"
DEFAULT_SUPPORT_EMAIL = ""
DEFAULT_PRIVACY_POLICY_URL = ""
DEFAULT_TERMS_URL = ""
DEFAULT_STUDENT_EMAIL_TEMPLATE = "a{process_number}@escola.example"
DEFAULT_STUDENT_EMAIL_REGEX = r"^a(?P<process_number>\d+)@escola\.example$"
DEFAULT_DIRECTOR_EMAIL_REGEX = r"^[a-z]+(?:\.[a-z]+)+@escola\.example$"
DEFAULT_TECHNICIAN_EMAIL_REGEX = r"^[a-z]+(?:-[a-z]+)+@escola\.example$"


@dataclass(frozen=True)
class InstitutionConfig:
    product_name: str
    platform_name: str
    institution_name: str
    institution_short_name: str
    school_email_domain: str
    public_domain: str
    country: str
    language: str
    timezone: str
    support_email: str
    privacy_policy_url: str
    terms_url: str
    student_email_template: str
    student_email_regex: str
    director_email_regex: str
    technician_email_regex: str


@dataclass(frozen=True)
class InstitutionBranding:
    logo_url: str | None
    primary_color: str | None
    secondary_color: str | None
    website_url: str | None


def _env(name: str, default: str) -> str:
    value = os.environ.get(name)
    if value is None or value.strip() == "":
        return default
    return value.strip()


def _normalized_domain(value: str) -> str:
    return value.strip().lower().removeprefix("@")


def _blank_to_none(value: str | None) -> str | None:
    normalized = (value or "").strip()
    return normalized or None


def _load_persisted_institution_profile():
    try:
        from django.apps import apps
        from django.db import DatabaseError, OperationalError, ProgrammingError

        if not apps.ready:
            return None

        from users.models import InstitutionProfile

        return InstitutionProfile.objects.filter(pk=1).first()
    except (LookupError, RuntimeError, DatabaseError, OperationalError, ProgrammingError):
        return None


def get_institution_config() -> InstitutionConfig:
    return InstitutionConfig(
        product_name=_env("SIGEE_PRODUCT_NAME", DEFAULT_PRODUCT_NAME),
        platform_name=_env("SIGEE_PLATFORM_NAME", DEFAULT_PLATFORM_NAME),
        institution_name=_env("SIGEE_INSTITUTION_NAME", DEFAULT_INSTITUTION_NAME),
        institution_short_name=_env("SIGEE_INSTITUTION_SHORT_NAME", DEFAULT_INSTITUTION_SHORT_NAME),
        school_email_domain=_normalized_domain(_env("SIGEE_SCHOOL_EMAIL_DOMAIN", DEFAULT_SCHOOL_EMAIL_DOMAIN)),
        public_domain=_env("SIGEE_PUBLIC_DOMAIN", DEFAULT_PUBLIC_DOMAIN),
        country=_env("SIGEE_COUNTRY", DEFAULT_COUNTRY),
        language=_env("SIGEE_LANGUAGE", DEFAULT_LANGUAGE),
        timezone=_env("SIGEE_TIMEZONE", DEFAULT_TIMEZONE),
        support_email=_env("SIGEE_SUPPORT_EMAIL", DEFAULT_SUPPORT_EMAIL),
        privacy_policy_url=_env("SIGEE_PRIVACY_POLICY_URL", DEFAULT_PRIVACY_POLICY_URL),
        terms_url=_env("SIGEE_TERMS_URL", DEFAULT_TERMS_URL),
        student_email_template=_env("SIGEE_STUDENT_EMAIL_TEMPLATE", DEFAULT_STUDENT_EMAIL_TEMPLATE),
        student_email_regex=_env("SIGEE_STUDENT_EMAIL_REGEX", DEFAULT_STUDENT_EMAIL_REGEX),
        director_email_regex=_env("SIGEE_DIRECTOR_EMAIL_REGEX", DEFAULT_DIRECTOR_EMAIL_REGEX),
        technician_email_regex=_env("SIGEE_TECHNICIAN_EMAIL_REGEX", DEFAULT_TECHNICIAN_EMAIL_REGEX),
    )


def get_effective_institution_config() -> InstitutionConfig:
    config = get_institution_config()
    profile = _load_persisted_institution_profile()
    if not profile:
        return config

    updates = {}
    field_map = {
        "institution_name": "institution_name",
        "institution_short_name": "short_name",
        "platform_name": "platform_name",
        "country": "country",
        "language": "language",
        "timezone": "timezone",
        "public_domain": "public_domain",
        "support_email": "support_email",
        "privacy_policy_url": "privacy_policy_url",
        "terms_url": "terms_url",
    }
    for config_field, profile_field in field_map.items():
        value = _blank_to_none(getattr(profile, profile_field, ""))
        if value is not None:
            updates[config_field] = value

    if not updates:
        return config

    return replace(config, **updates)


def get_institution_branding() -> InstitutionBranding:
    profile = _load_persisted_institution_profile()
    if not profile:
        return InstitutionBranding(logo_url=None, primary_color=None, secondary_color=None, website_url=None)

    return InstitutionBranding(
        logo_url=_blank_to_none(getattr(profile, "logo_url", "")),
        primary_color=_blank_to_none(getattr(profile, "primary_color", "")),
        secondary_color=_blank_to_none(getattr(profile, "secondary_color", "")),
        website_url=_blank_to_none(getattr(profile, "website", "")),
    )


def get_product_name() -> str:
    return get_institution_config().product_name


def get_platform_name() -> str:
    return get_institution_config().platform_name


def get_institution_name() -> str:
    return get_institution_config().institution_name


def get_institution_short_name() -> str:
    return get_institution_config().institution_short_name


def get_school_email_domain() -> str:
    return get_institution_config().school_email_domain


def get_public_domain() -> str:
    return get_institution_config().public_domain


def get_student_email_template() -> str:
    return get_institution_config().student_email_template


def get_student_email_example() -> str:
    return format_student_email("12345")


def format_student_email(process_number: str | int | None) -> str:
    normalized = str(process_number or "").strip()
    if not normalized:
        return ""
    return get_student_email_template().format(process_number=normalized)


def get_student_email_pattern():
    return re.compile(get_institution_config().student_email_regex, re.IGNORECASE)


def get_director_email_pattern():
    return re.compile(get_institution_config().director_email_regex, re.IGNORECASE)


def get_technician_email_pattern():
    return re.compile(get_institution_config().technician_email_regex, re.IGNORECASE)


def extract_student_process_number_from_email(email: str) -> str:
    if not email:
        return ""
    match = get_student_email_pattern().match(email.strip())
    if not match:
        return ""
    if "process_number" in match.groupdict():
        return match.group("process_number") or ""
    if match.groups():
        return match.group(1) or ""
    return ""
