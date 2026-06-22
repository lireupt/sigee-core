"""P3 — Invite history scope: DC sees only current school year; SuperDC sees all."""

import hashlib
import uuid

import pytest
from django.conf import settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from tests.helpers.director_scope import assign_director_to_course, ensure_class_group
from users.models import (
    Course,
    Invite,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
    User,
)


INVITE_URL = "/api/invites/?target_role=student"


def _year(code, is_active=False):
    return SchoolYear.objects.create(
        code=code,
        starts_on="2024-09-01",
        ends_on="2025-08-31",
        status=SchoolYear.STATUS_ACTIVE if is_active else SchoolYear.STATUS_CLOSED,
    )


def _course(code="TIS_SCOPE"):
    return Course.objects.create(name=f"Curso {code}", code=code)


def _director(course, school_year):
    user = User.objects.create_user(
        username="dir_scope_test",
        email="dir_scope@school.test",
        role="director",
        password="pass",
    )
    assign_director_to_course(user, course, school_year=school_year, curricular_year=2, class_group_code="A")
    return user


def _super_director():
    return User.objects.create_user(
        username="superdc_scope",
        email="superdc_scope@school.test",
        role="super_director",
        password="pass",
    )


def _invite(course, school_year_code, email_suffix):
    raw = str(uuid.uuid4())
    token_hash = hashlib.sha256(f"{raw}{settings.SECRET_KEY}".encode()).hexdigest()
    return Invite.objects.create(
        email=f"a{email_suffix}@escola.example",
        target_role="student",
        scope_course=course,
        scope_school_year=school_year_code,
        status="pending",
        expires_at=timezone.now() + timezone.timedelta(days=7),
        token_hash=token_hash,
    )


def _auth_client(user, acting_context="director"):
    client = APIClient()
    client.force_authenticate(user=user)
    client.defaults["HTTP_X_ACTING_CONTEXT"] = acting_context
    return client


@pytest.mark.django_db
def test_dc_sees_only_current_year_invites():
    active_year = _year("2024/2025", is_active=True)
    old_year = _year("2023/2024", is_active=False)
    course = _course()
    director = _director(course, active_year)

    invite_current = _invite(course, active_year.code, "11111")
    _invite(course, old_year.code, "22222")  # older year — should not appear

    client = _auth_client(director)
    response = client.get(INVITE_URL)
    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    emails = [item["email"] for item in data.get("results", data if isinstance(data, list) else [])]
    assert invite_current.email in emails
    assert "a22222@escola.example" not in emails


@pytest.mark.django_db
def test_super_dc_sees_all_years():
    active_year = _year("2024/2025", is_active=True)
    old_year = _year("2023/2024", is_active=False)
    course = _course("TIS_SDC")
    super_dc = _super_director()

    _invite(course, active_year.code, "33333")
    _invite(course, old_year.code, "44444")

    client = _auth_client(super_dc, acting_context="super_director")
    response = client.get(INVITE_URL)
    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    emails = [item["email"] for item in data.get("results", data if isinstance(data, list) else [])]
    assert "a33333@escola.example" in emails
    assert "a44444@escola.example" in emails
