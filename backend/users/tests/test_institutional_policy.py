import pytest

from users.models import User
from users.services.institutional_policy import (
    classify_institutional_email,
    get_auth_allowed_domains,
    is_allowed_auth_domain,
    is_allowed_school_email,
    matches_director_email,
    matches_student_email,
    matches_technician_email,
)


def test_default_allowed_school_email_falls_back_to_neutral_demo_domain(monkeypatch):
    monkeypatch.delenv("AUTH_ALLOWED_EMAIL_DOMAINS", raising=False)
    monkeypatch.delenv("SIGEE_SCHOOL_EMAIL_DOMAIN", raising=False)

    assert get_auth_allowed_domains() == ["escola.example"]
    assert is_allowed_school_email("user@escola.example") is True


def test_non_allowed_domain_is_blocked(monkeypatch):
    monkeypatch.delenv("AUTH_ALLOWED_EMAIL_DOMAINS", raising=False)
    monkeypatch.delenv("SIGEE_SCHOOL_EMAIL_DOMAIN", raising=False)

    assert is_allowed_auth_domain("user@example.com") is False


def test_allowed_domains_env_override_is_used(monkeypatch):
    monkeypatch.setenv("AUTH_ALLOWED_EMAIL_DOMAINS", "school.example, staff.example")

    assert get_auth_allowed_domains() == ["school.example", "staff.example"]
    assert is_allowed_school_email("teacher@staff.example") is True
    assert is_allowed_school_email("teacher@escola.example") is False


def test_role_email_regex_wrappers_use_neutral_demo_defaults(monkeypatch):
    monkeypatch.delenv("SIGEE_STUDENT_EMAIL_REGEX", raising=False)
    monkeypatch.delenv("SIGEE_DIRECTOR_EMAIL_REGEX", raising=False)
    monkeypatch.delenv("SIGEE_TECHNICIAN_EMAIL_REGEX", raising=False)

    assert matches_student_email("a12345@escola.example") is True
    assert matches_student_email("nome.apelido@escola.example") is False

    assert matches_director_email("nome.apelido@escola.example") is True
    assert matches_director_email("a12345@escola.example") is False

    assert matches_technician_email("nome-apelido@escola.example") is True
    assert matches_technician_email("nome.apelido@escola.example") is False


def test_classify_institutional_email_uses_neutral_demo_defaults(monkeypatch):
    monkeypatch.delenv("AUTH_ALLOWED_EMAIL_DOMAINS", raising=False)
    monkeypatch.delenv("SIGEE_SCHOOL_EMAIL_DOMAIN", raising=False)
    monkeypatch.delenv("SIGEE_STUDENT_EMAIL_REGEX", raising=False)
    monkeypatch.delenv("SIGEE_DIRECTOR_EMAIL_REGEX", raising=False)
    monkeypatch.delenv("SIGEE_TECHNICIAN_EMAIL_REGEX", raising=False)

    assert classify_institutional_email("a12345@escola.example") == "student"
    assert classify_institutional_email("nome.apelido@escola.example") == "director"
    assert classify_institutional_email("nome-apelido@escola.example") == "technician"
    assert classify_institutional_email("secretaria@escola.example") == "institutional"
    assert classify_institutional_email("user@example.com") == "external"
    assert classify_institutional_email("user@other.example") == "external"


@pytest.mark.django_db
def test_policy_does_not_change_google_login_hd_mismatch_behavior(monkeypatch):
    from rest_framework import status
    from rest_framework.test import APIClient

    def fake_verify(_provider, _token):
        return {
            "raw": {
                "email": "a24680@escola.example",
                "email_verified": True,
                "hd": "other-workspace.example",
                "given_name": "Aluno",
                "family_name": "Teste",
            }
        }

    # Explicitly configure a generic institutional domain so this test remains independent of defaults.
    monkeypatch.setenv("SIGEE_SCHOOL_EMAIL_DOMAIN", "escola.example")
    monkeypatch.setenv("SIGEE_STUDENT_EMAIL_REGEX", r"^a(?P<process_number>\d+)@escola.example$")
    monkeypatch.delenv("AUTH_ALLOWED_EMAIL_DOMAINS", raising=False)
    monkeypatch.setattr("users.utils.external_auth.verify_external_id_token", fake_verify)

    response = APIClient().post(
        "/dj-rest-auth/google/",
        {"id_token": "fake-token"},
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    assert User.objects.filter(email="a24680@escola.example", role="student").exists()
