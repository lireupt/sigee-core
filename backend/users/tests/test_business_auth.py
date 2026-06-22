"""Phase 7 — business auth: tutor + company share login + password reset.

Covers the changes that made ``/api/auth/company/login/`` and
``/api/auth/company/password/reset/`` accept both ``role="company"`` and
``role="company_tutor"``, plus the new ``/api/auth/business/*`` aliases.
"""

import pytest
from django.core import mail
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework import status
from rest_framework.test import APIClient

from users.models import CompanyProfile, CompanyTutor, PasswordResetToken, User


def _create_company_user(email: str = "company@example.com", password: str = "pass1234"):
    user = User.objects.create_user(
        username=email.split("@", 1)[0],
        email=email,
        password=password,
        role="company",
    )
    CompanyProfile.objects.create(
        user=user,
        nif="123456789",
        status=CompanyProfile.STATUS_APPROVED,
    )
    return user


def _create_company_tutor_user(
    email: str = "tutor@example.com",
    password: str = "pass1234",
    company: CompanyProfile | None = None,
):
    if company is None:
        owner = User.objects.create_user(
            username="ownerco",
            email="owner@example.com",
            password="ownerpass",
            role="company",
        )
        company = CompanyProfile.objects.create(
            user=owner,
            nif="987654321",
            status=CompanyProfile.STATUS_APPROVED,
        )
    user = User.objects.create_user(
        username=email.split("@", 1)[0],
        email=email,
        password=password,
        role="company_tutor",
    )
    CompanyTutor.objects.create(user=user, company=company)
    return user


@pytest.mark.django_db
def test_business_login_allows_company():
    client = APIClient()
    _create_company_user()

    resp = client.post(
        "/api/auth/business/login/",
        {"email": "company@example.com", "password": "pass1234"},
    )
    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["user"]["role"] == "company"
    assert "access" in resp.data


@pytest.mark.django_db
def test_business_login_allows_company_tutor():
    client = APIClient()
    _create_company_tutor_user()

    resp = client.post(
        "/api/auth/business/login/",
        {"email": "tutor@example.com", "password": "pass1234"},
    )
    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["user"]["role"] == "company_tutor"
    assert "access" in resp.data


@pytest.mark.django_db
def test_legacy_company_login_still_accepts_company_tutor():
    """The legacy ``/api/auth/company/login/`` was adapted (not replaced)
    so existing UIs continue to work for the institutional account *and*
    can now log a tutor in too."""

    client = APIClient()
    _create_company_tutor_user()

    resp = client.post(
        "/api/auth/company/login/",
        {"email": "tutor@example.com", "password": "pass1234"},
    )
    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["user"]["role"] == "company_tutor"


@pytest.mark.django_db
@pytest.mark.parametrize("role", ["student", "director", "super_director"])
def test_business_login_rejects_school_roles(role):
    client = APIClient()
    User.objects.create_user(
        username=f"sch_{role}",
        email=f"{role}@school.example.com",
        password="pass1234",
        role=role,
    )

    resp = client.post(
        "/api/auth/business/login/",
        {"email": f"{role}@school.example.com", "password": "pass1234"},
    )
    assert resp.status_code == status.HTTP_401_UNAUTHORIZED
    assert resp.data["detail"] == "Credenciais inválidas."


@pytest.mark.django_db
def test_business_password_reset_sends_email_for_company():
    client = APIClient()
    user = _create_company_user(email="reset-company@example.com")

    resp = client.post(
        "/api/auth/business/password/reset/",
        {"email": "reset-company@example.com"},
    )
    assert resp.status_code == status.HTTP_200_OK
    assert PasswordResetToken.objects.filter(user=user).count() == 1
    assert len(mail.outbox) == 1
    assert "Redefinição de password" in mail.outbox[0].subject


@pytest.mark.django_db
def test_business_password_reset_sends_email_for_company_tutor():
    client = APIClient()
    user = _create_company_tutor_user(email="reset-tutor@example.com")

    resp = client.post(
        "/api/auth/business/password/reset/",
        {"email": "reset-tutor@example.com"},
    )
    assert resp.status_code == status.HTTP_200_OK
    assert PasswordResetToken.objects.filter(user=user).count() == 1
    assert len(mail.outbox) == 1


@pytest.mark.django_db
def test_business_password_reset_neutral_for_unknown_email():
    client = APIClient()
    resp = client.post(
        "/api/auth/business/password/reset/",
        {"email": "ghost@example.com"},
    )
    assert resp.status_code == status.HTTP_200_OK
    assert PasswordResetToken.objects.count() == 0
    assert len(mail.outbox) == 0


@pytest.mark.django_db
def test_business_password_reset_ignored_for_school_user():
    client = APIClient()
    User.objects.create_user(
        username="schoolstudent",
        email="school-student@example.com",
        password="pass1234",
        role="student",
    )

    resp = client.post(
        "/api/auth/business/password/reset/",
        {"email": "school-student@example.com"},
    )
    assert resp.status_code == status.HTTP_200_OK
    assert PasswordResetToken.objects.count() == 0
    assert len(mail.outbox) == 0


@pytest.mark.django_db
def test_business_password_reset_confirm_works_for_company_tutor():
    client = APIClient()
    user = _create_company_tutor_user(email="confirm-tutor@example.com")
    raw_token, _ = PasswordResetToken.issue_for_user(user)
    uid = urlsafe_base64_encode(force_bytes(user.pk))

    resp = client.post(
        "/api/auth/business/password/reset/confirm/",
        {
            "uid": uid,
            "token": raw_token,
            "password1": "NewPass123!",
            "password2": "NewPass123!",
        },
    )
    assert resp.status_code == status.HTTP_200_OK
    user.refresh_from_db()
    assert user.check_password("NewPass123!")


@pytest.mark.django_db
def test_business_password_reset_confirm_rejects_school_role():
    """Even with a valid token, a school role cannot reset via this flow.

    Defence-in-depth: we don't expect students/directors to ever obtain a
    token here (the request endpoint never issues one), but the confirm
    endpoint must still gate the role.
    """

    client = APIClient()
    user = User.objects.create_user(
        username="schooluser",
        email="school@example.com",
        password="pass1234",
        role="student",
    )
    raw_token, _ = PasswordResetToken.issue_for_user(user)
    uid = urlsafe_base64_encode(force_bytes(user.pk))

    resp = client.post(
        "/api/auth/business/password/reset/confirm/",
        {
            "uid": uid,
            "token": raw_token,
            "password1": "NewPass123!",
            "password2": "NewPass123!",
        },
    )
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    user.refresh_from_db()
    assert user.check_password("pass1234")
