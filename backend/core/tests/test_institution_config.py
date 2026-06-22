import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from core.institution.auth import get_allowed_email_domains, get_auth_provider, is_allowed_email_domain
from core.institution.config import (
    extract_student_process_number_from_email,
    format_student_email,
    get_effective_institution_config,
    get_institution_branding,
    get_institution_config,
    get_student_email_example,
)
from core.institution.features import feature_enabled
from users.models import InstitutionProfile
from users.serializers import InstitutionProfileSerializer


CONFIG_ENV_VARS = [
    "SIGEE_PRODUCT_NAME",
    "SIGEE_PLATFORM_NAME",
    "SIGEE_INSTITUTION_NAME",
    "SIGEE_INSTITUTION_SHORT_NAME",
    "SIGEE_SCHOOL_EMAIL_DOMAIN",
    "SIGEE_PUBLIC_DOMAIN",
    "SIGEE_COUNTRY",
    "SIGEE_LANGUAGE",
    "SIGEE_TIMEZONE",
    "SIGEE_SUPPORT_EMAIL",
    "SIGEE_PRIVACY_POLICY_URL",
    "SIGEE_TERMS_URL",
    "SIGEE_STUDENT_EMAIL_TEMPLATE",
    "SIGEE_STUDENT_EMAIL_REGEX",
    "SIGEE_DIRECTOR_EMAIL_REGEX",
    "SIGEE_TECHNICIAN_EMAIL_REGEX",
    "AUTH_ALLOWED_EMAIL_DOMAINS",
    "AUTH_PROVIDER",
    "FEATURE_SUPER_DIRECTOR",
    "FEATURE_COMPANY_TUTOR_WORKFLOW",
    "FEATURE_DAILY_LOG_VALIDATION",
    "FEATURE_RETROACTIVE_CORRECTION",
]


def clear_config_env(monkeypatch):
    for name in CONFIG_ENV_VARS:
        monkeypatch.delenv(name, raising=False)


def test_institution_config_defaults_are_neutral(monkeypatch):
    clear_config_env(monkeypatch)

    config = get_institution_config()

    assert config.product_name == "SIGEE"
    assert config.platform_name == "SIGEE"
    assert config.institution_name == "Escola de Demonstração"
    assert config.institution_short_name == "DEMO"
    assert config.school_email_domain == "escola.example"
    assert format_student_email("12345") == "a12345@escola.example"
    assert get_student_email_example() == "a12345@escola.example"
    assert extract_student_process_number_from_email("a12345@escola.example") == "12345"
    assert is_allowed_email_domain("user@escola.example") is True
    assert is_allowed_email_domain("user@other.example") is False
    assert is_allowed_email_domain("user@example.com") is False
    assert get_auth_provider() == "google"


def test_institution_config_can_be_overridden(monkeypatch):
    clear_config_env(monkeypatch)
    monkeypatch.setenv("SIGEE_PLATFORM_NAME", "Estagios Demo")
    monkeypatch.setenv("SIGEE_INSTITUTION_SHORT_NAME", "DEMO")
    monkeypatch.setenv("SIGEE_SCHOOL_EMAIL_DOMAIN", "school.example")
    monkeypatch.setenv("SIGEE_PUBLIC_DOMAIN", "estagios.school.example")
    monkeypatch.setenv("SIGEE_SUPPORT_EMAIL", "suporte@school.example")
    monkeypatch.setenv("SIGEE_PRIVACY_POLICY_URL", "https://school.example/privacy")
    monkeypatch.setenv("SIGEE_TERMS_URL", "https://school.example/terms")
    monkeypatch.setenv("SIGEE_STUDENT_EMAIL_TEMPLATE", "student-{process_number}@school.example")
    monkeypatch.setenv("SIGEE_STUDENT_EMAIL_REGEX", r"^student-(?P<process_number>\d+)@school\.example$")
    monkeypatch.setenv("AUTH_ALLOWED_EMAIL_DOMAINS", "school.example,staff.example")
    monkeypatch.setenv("AUTH_PROVIDER", "local")

    assert format_student_email("987") == "student-987@school.example"
    assert extract_student_process_number_from_email("student-987@school.example") == "987"
    assert get_allowed_email_domains() == ["school.example", "staff.example"]
    assert is_allowed_email_domain("teacher@staff.example") is True
    assert get_auth_provider() == "local"
    assert get_institution_config().platform_name == "Estagios Demo"
    assert get_institution_config().institution_short_name == "DEMO"
    assert get_institution_config().public_domain == "estagios.school.example"
    assert get_institution_config().support_email == "suporte@school.example"
    assert get_institution_config().privacy_policy_url == "https://school.example/privacy"
    assert get_institution_config().terms_url == "https://school.example/terms"


def test_feature_flags_default_and_env_override(monkeypatch):
    clear_config_env(monkeypatch)
    monkeypatch.setenv("FEATURE_LOCAL_AUTH", "true")
    monkeypatch.setenv("FEATURE_DAILY_LOG_VALIDATION", "0")

    assert feature_enabled("SUPER_DIRECTOR") is True
    assert feature_enabled("FEATURE_LOCAL_AUTH") is True
    assert feature_enabled("DAILY_LOG_VALIDATION") is False


@pytest.mark.django_db
def test_effective_config_uses_env_when_profile_is_absent(monkeypatch):
    clear_config_env(monkeypatch)
    InstitutionProfile.objects.filter(pk=1).delete()
    monkeypatch.setenv("SIGEE_INSTITUTION_NAME", "Escola Exemplo")
    monkeypatch.setenv("SIGEE_PUBLIC_DOMAIN", "estagios.school.example")
    monkeypatch.setenv("SIGEE_SUPPORT_EMAIL", "suporte@school.example")

    config = get_effective_institution_config()
    branding = get_institution_branding()

    assert config.institution_name == "Escola Exemplo"
    assert config.public_domain == "estagios.school.example"
    assert config.support_email == "suporte@school.example"
    assert branding.logo_url is None
    assert branding.website_url is None


@pytest.mark.django_db
def test_effective_config_prefers_persisted_profile_for_supported_fields(monkeypatch):
    clear_config_env(monkeypatch)
    monkeypatch.setenv("SIGEE_PLATFORM_NAME", "Nome Plataforma Ambiente")
    monkeypatch.setenv("SIGEE_INSTITUTION_NAME", "Nome por Ambiente")
    monkeypatch.setenv("SIGEE_INSTITUTION_SHORT_NAME", "ENV")
    monkeypatch.setenv("SIGEE_COUNTRY", "ES")
    monkeypatch.setenv("SIGEE_LANGUAGE", "es-ES")
    monkeypatch.setenv("SIGEE_TIMEZONE", "Europe/Madrid")
    monkeypatch.setenv("SIGEE_PUBLIC_DOMAIN", "env.school.example")
    monkeypatch.setenv("SIGEE_SUPPORT_EMAIL", "env-support@school.example")
    monkeypatch.setenv("SIGEE_PRIVACY_POLICY_URL", "https://env.school.example/privacy")
    monkeypatch.setenv("SIGEE_TERMS_URL", "https://env.school.example/terms")
    InstitutionProfile.objects.create(
        institution_name="Nome Persistido",
        short_name="PERSIST",
        platform_name="Plataforma Persistida",
        country="PT",
        language="pt-PT",
        timezone="Europe/Lisbon",
        public_domain="persist.school.example",
        support_email="support@persist.school.example",
        logo_url="https://assets.school.example/logo.png",
        primary_color="#123456",
        secondary_color="#abcdef",
        website="https://www.school.example",
        privacy_policy_url="https://www.school.example/privacy",
        terms_url="https://www.school.example/terms",
    )

    config = get_effective_institution_config()
    branding = get_institution_branding()

    assert config.institution_name == "Nome Persistido"
    assert config.institution_short_name == "PERSIST"
    assert config.platform_name == "Plataforma Persistida"
    assert config.country == "PT"
    assert config.language == "pt-PT"
    assert config.timezone == "Europe/Lisbon"
    assert config.public_domain == "persist.school.example"
    assert config.support_email == "support@persist.school.example"
    assert config.privacy_policy_url == "https://www.school.example/privacy"
    assert config.terms_url == "https://www.school.example/terms"
    assert branding.logo_url == "https://assets.school.example/logo.png"
    assert branding.website_url == "https://www.school.example"
    assert branding.primary_color == "#123456"
    assert branding.secondary_color == "#abcdef"


@pytest.mark.django_db
def test_effective_config_uses_env_when_persisted_fields_are_empty(monkeypatch):
    clear_config_env(monkeypatch)
    monkeypatch.setenv("SIGEE_PLATFORM_NAME", "Nome Plataforma Ambiente")
    monkeypatch.setenv("SIGEE_INSTITUTION_NAME", "Nome Ambiente")
    monkeypatch.setenv("SIGEE_INSTITUTION_SHORT_NAME", "ENV")
    monkeypatch.setenv("SIGEE_PUBLIC_DOMAIN", "env.school.example")
    InstitutionProfile.objects.create()

    config = get_effective_institution_config()
    branding = get_institution_branding()

    assert config.platform_name == "Nome Plataforma Ambiente"
    assert config.institution_name == "Nome Ambiente"
    assert config.institution_short_name == "ENV"
    assert config.public_domain == "env.school.example"
    assert branding.logo_url is None
    assert branding.primary_color is None
    assert branding.secondary_color is None
    assert branding.website_url is None


@pytest.mark.django_db
def test_public_institution_config_endpoint_defaults_to_neutral_demo(monkeypatch):
    clear_config_env(monkeypatch)
    InstitutionProfile.objects.filter(pk=1).delete()

    response = APIClient().get(reverse("institution-config-public"))

    assert response.status_code == 200
    assert response.data["product_name"] == "SIGEE"
    assert response.data["platform_name"] == "SIGEE"
    assert response.data["institution_name"] == "Escola de Demonstração"
    assert response.data["public_domain"] == ""
    assert response.data["support_email"] == ""
    assert response.data["privacy_policy_url"] == ""
    assert response.data["terms_url"] == ""
    assert response.data["auth_provider"] == "google"
    assert response.data["allowed_email_domains"] == ["escola.example"]
    assert response.data["student_email_preview_template"] == "a{process_number}@escola.example"
    assert response.data["features"]["super_director"] is True
    assert response.data["branding"] == {
        "logo_url": None,
        "primary_color": None,
        "secondary_color": None,
        "website_url": None,
    }


@pytest.mark.django_db
def test_public_institution_config_endpoint_uses_env_and_profile(monkeypatch):
    clear_config_env(monkeypatch)
    monkeypatch.setenv("SIGEE_PRODUCT_NAME", "SIGEE")
    monkeypatch.setenv("SIGEE_PLATFORM_NAME", "Estagios Demo")
    monkeypatch.setenv("SIGEE_INSTITUTION_NAME", "Nome Ambiente")
    monkeypatch.setenv("SIGEE_INSTITUTION_SHORT_NAME", "DEMO")
    monkeypatch.setenv("SIGEE_SCHOOL_EMAIL_DOMAIN", "school.example")
    monkeypatch.setenv("SIGEE_SUPPORT_EMAIL", "env-support@school.example")
    monkeypatch.setenv("SIGEE_PRIVACY_POLICY_URL", "https://env.school.example/privacy")
    monkeypatch.setenv("SIGEE_TERMS_URL", "https://env.school.example/terms")
    monkeypatch.setenv("AUTH_ALLOWED_EMAIL_DOMAINS", "school.example,staff.example")
    monkeypatch.setenv("AUTH_PROVIDER", "local")
    monkeypatch.setenv("FEATURE_DAILY_LOG_VALIDATION", "false")
    InstitutionProfile.objects.create(
        institution_name="Nome Persistido",
        short_name="PERSIST",
        platform_name="Plataforma Persistida",
        country="PT",
        language="pt-PT",
        timezone="Europe/Lisbon",
        public_domain="persist.school.example",
        support_email="support@persist.school.example",
        logo_url="https://assets.school.example/logo.png",
        primary_color="#112233",
        secondary_color="#445566",
        website="https://www.school.example",
        privacy_policy_url="https://www.school.example/privacy",
        terms_url="https://www.school.example/terms",
    )

    response = APIClient().get(reverse("institution-config-public"))

    assert response.status_code == 200
    assert response.data["platform_name"] == "Plataforma Persistida"
    assert response.data["institution_name"] == "Nome Persistido"
    assert response.data["institution_short_name"] == "PERSIST"
    assert response.data["country"] == "PT"
    assert response.data["language"] == "pt-PT"
    assert response.data["timezone"] == "Europe/Lisbon"
    assert response.data["public_domain"] == "persist.school.example"
    assert response.data["support_email"] == "support@persist.school.example"
    assert response.data["privacy_policy_url"] == "https://www.school.example/privacy"
    assert response.data["terms_url"] == "https://www.school.example/terms"
    assert response.data["auth_provider"] == "local"
    assert response.data["allowed_email_domains"] == ["school.example", "staff.example"]
    assert response.data["features"]["daily_log_validation"] is False
    assert response.data["branding"] == {
        "logo_url": "https://assets.school.example/logo.png",
        "primary_color": "#112233",
        "secondary_color": "#445566",
        "website_url": "https://www.school.example",
    }


@pytest.mark.django_db
def test_public_institution_config_endpoint_does_not_expose_internal_patterns_or_secrets(monkeypatch):
    clear_config_env(monkeypatch)
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "secret-value")
    monkeypatch.setenv("SIGEE_STUDENT_EMAIL_REGEX", r"^internal-(?P<process_number>\d+)@school\.example$")

    response = APIClient().get(reverse("institution-config-public"))

    assert response.status_code == 200
    payload = response.data
    payload_text = str(payload)
    assert "regex" not in payload_text.lower()
    assert "secret-value" not in payload_text
    assert "GOOGLE_CLIENT_SECRET" not in payload_text


@pytest.mark.django_db
def test_institution_profile_can_be_created_with_empty_generic_fields():
    profile = InstitutionProfile.objects.create()
    profile.refresh_from_db()

    assert profile.short_name == ""
    assert profile.platform_name == ""
    assert profile.country == ""
    assert profile.language == ""
    assert profile.timezone == ""
    assert profile.public_domain == ""
    assert profile.primary_color == ""
    assert profile.secondary_color == ""
    assert profile.support_email == ""
    assert profile.privacy_policy_url == ""
    assert profile.terms_url == ""


@pytest.mark.django_db
def test_institution_profile_serializer_exposes_generic_fields():
    profile = InstitutionProfile.objects.create(
        institution_name="Escola",
        short_name="ESC",
        platform_name="SIGEE Escola",
        country="PT",
        language="pt-PT",
        timezone="Europe/Lisbon",
        public_domain="estagios.escola.example",
        primary_color="#123456",
        secondary_color="#abcdef",
        support_email="suporte@escola.example",
        privacy_policy_url="https://escola.example/privacy",
        terms_url="https://escola.example/terms",
    )

    data = InstitutionProfileSerializer(profile).data

    for field in [
        "institution_name",
        "short_name",
        "platform_name",
        "country",
        "language",
        "timezone",
        "public_domain",
        "primary_color",
        "secondary_color",
        "support_email",
        "privacy_policy_url",
        "terms_url",
        "logo_url",
        "website",
        "updated_at",
    ]:
        assert field in data
    assert data["short_name"] == "ESC"
    assert data["support_email"] == "suporte@escola.example"
