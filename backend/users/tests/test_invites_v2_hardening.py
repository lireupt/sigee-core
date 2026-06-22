from datetime import timedelta
from unittest.mock import patch

import pytest
from django.db import IntegrityError, transaction
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from tests.helpers.director_scope import assign_director_to_course
from users.models import (
    ClassGroup,
    Course,
    CurricularYear,
    DirectorProfile,
    Invite,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
    StudentProfile,
    User,
)


@pytest.fixture(autouse=True)
def escola_school_domain(monkeypatch):
    """Pin school-domain config to escola.example for this module."""
    monkeypatch.setenv("SIGEE_SCHOOL_EMAIL_DOMAIN", "escola.example")
    monkeypatch.setenv("SIGEE_STUDENT_EMAIL_TEMPLATE", "a{process_number}@escola.example")
    monkeypatch.setenv("SIGEE_STUDENT_EMAIL_REGEX", r"^a(?P<process_number>\d+)@escola.example$")
    monkeypatch.setenv("SIGEE_DIRECTOR_EMAIL_REGEX", r"^[a-z]+(?:\.[a-z]+)+@escola.example$")
    monkeypatch.setenv("SIGEE_TECHNICIAN_EMAIL_REGEX", r"^[a-z]+(?:-[a-z]+)+@escola.example$")
    monkeypatch.delenv("AUTH_ALLOWED_EMAIL_DOMAINS", raising=False)


def _ensure_class_group(course, *, school_year, curricular_year=2, code="2A"):
    from tests.helpers.director_scope import ensure_class_group as _shared_ensure
    return _shared_ensure(course, school_year=school_year, curricular_year=curricular_year, code=code)


def _make_director(email: str):
    user = User.objects.create_user(
        username=email.split("@")[0],
        email=email,
        password="pass1234",
        role="director",
    )
    profile = DirectorProfile.objects.create(user=user)
    return user, profile


def _grant_course(director_profile, course):
    assign_director_to_course(director_profile.user, course)


def _grant_operational_course_year(user, course, school_year, curricular_years):
    group = OperationalGroup.objects.create(
        name=f"Grupo {course.code}",
        is_active=True,
    )
    OperationalGroupMembership.objects.create(
        group=group,
        user=user,
        role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
    )
    link = OperationalGroupCourse.objects.create(group=group, course=course)
    for value in curricular_years:
        CurricularYear.objects.update_or_create(
            value=value,
            defaults={"label": f"{value}.º ano", "ordering": value, "is_active": True},
        )
    link.curricular_years.set(CurricularYear.objects.filter(value__in=curricular_years))
    return group


@pytest.mark.django_db
def test_unique_active_invite_constraint_blocks_duplicate_rows():
    course = Course.objects.create(name="TIS", code="TIS")
    Invite.objects.create(
        email="a12345@escola.example",
        role="student",
        target_role="student",
        status=Invite.STATUS_PENDING,
        token_hash=Invite.hash_token("tok-1"),
        expires_at=timezone.now() + timedelta(days=7),
        scope_course=course,
        scope_school_year="2025/2026",
        meta={"course_id": str(course.id), "school_year": "2025/2026", "curricular_year": 2},
    )
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            Invite.objects.create(
                email="A12345@escola.example",
                role="student",
                target_role="student",
                status=Invite.STATUS_PENDING,
                token_hash=Invite.hash_token("tok-2"),
                expires_at=timezone.now() + timedelta(days=7),
                scope_course=course,
                scope_school_year="2025/2026",
                meta={"course_id": str(course.id), "school_year": "2025/2026", "curricular_year": 2},
            )


@pytest.mark.django_db
@patch("users.invite_views.send_student_invite_email")
def test_create_duplicate_returns_conflict_with_existing_invite_payload(_send_email):
    director, director_profile = _make_director("dir@escola.example")
    course = Course.objects.create(name="ENG", code="ENG")
    _grant_course(director_profile, course)
    school_year = SchoolYear.objects.get(code="2025/2026")
    cg = _ensure_class_group(course, school_year=school_year)

    client = APIClient()
    client.force_authenticate(director)
    payload = {
        "email": "a54321@escola.example",
        "role": "student",
        "meta": {
            "course_id": str(course.id),
            "class_group_id": cg.id,
            "school_year": "2025/2026", "curricular_year": 2,
            "nif": "123456789",
        },
    }
    first = client.post("/api/invites/", payload, format="json")
    assert first.status_code == status.HTTP_201_CREATED

    second = client.post("/api/invites/", payload, format="json")
    assert second.status_code == status.HTTP_409_CONFLICT
    assert "invite" in second.data


@pytest.mark.django_db
@patch("users.invite_views.send_student_invite_email")
def test_director_student_invite_validates_curricular_year_scope(_send_email):
    director, _profile = _make_director("scoped-invite@escola.example")
    course = Course.objects.create(name="Informática", code="INF")
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-07-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    assign_director_to_course(
        director,
        course,
        school_year=school_year,
        curricular_year=2,
        class_group_code="2A",
    )
    # Use distinct base turmas so both ClassGroups coexist in the same year
    # (unique constraint is per (school_year, turma)).
    allowed_cg = _ensure_class_group(course, school_year=school_year, curricular_year=2, code="A")
    blocked_cg = _ensure_class_group(course, school_year=school_year, curricular_year=3, code="B")

    client = APIClient()
    client.force_authenticate(director)

    allowed = client.post(
        "/api/invites/",
        {
            "process_number": "54321",
            "role": "student",
            "meta": {
                "course_id": str(course.id),
                "class_group_id": allowed_cg.id,
                "school_year": school_year.code,
                "curricular_year": 2,
                "nif": "123456789",
            },
        },
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )
    blocked = client.post(
        "/api/invites/",
        {
            "process_number": "54322",
            "role": "student",
            "meta": {
                "course_id": str(course.id),
                "class_group_id": blocked_cg.id,
                "school_year": school_year.code,
                "curricular_year": 3,
                "nif": "123456789",
            },
        },
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert allowed.status_code == status.HTTP_201_CREATED
    assert Invite.objects.get(email="a54321@escola.example").meta["curricular_year"] == 2
    assert blocked.status_code == status.HTTP_403_FORBIDDEN
    assert "Não tem permissão" in blocked.data["detail"]


@pytest.mark.django_db
@patch("users.invite_views.send_student_invite_email")
def test_resend_and_revoke_are_scoped_to_creator_or_course(_send_email):
    d1, d1_profile = _make_director("d1@escola.example")
    d2, d2_profile = _make_director("d2@escola.example")
    c1 = Course.objects.create(name="TIS", code="TIS")
    c2 = Course.objects.create(name="MEC", code="MEC")
    _grant_course(d1_profile, c1)
    _grant_course(d2_profile, c2)

    invite = Invite.objects.create(
        email="a11111@escola.example",
        role="student",
        target_role="student",
        status=Invite.STATUS_PENDING,
        token_hash=Invite.hash_token("tok-r1"),
        expires_at=timezone.now() + timedelta(days=7),
        created_by=d1,
        scope_course=c1,
        scope_school_year="2025/2026",
        meta={"course_id": str(c1.id), "school_year": "2025/2026", "curricular_year": 2},
    )

    client = APIClient()
    client.force_authenticate(d2)
    resend = client.post(reverse("invites-resend", args=[invite.id]))
    revoke = client.post(reverse("invites-revoke", args=[invite.id]))
    assert resend.status_code == status.HTTP_404_NOT_FOUND
    assert revoke.status_code == status.HTTP_404_NOT_FOUND

    client.force_authenticate(d1)
    resend_ok = client.post(reverse("invites-resend", args=[invite.id]))
    assert resend_ok.status_code == status.HTTP_200_OK
    invite.refresh_from_db()
    assert invite.resend_count == 1


@pytest.mark.django_db
def test_accept_is_idempotent_for_same_user():
    course = Course.objects.create(name="ELE", code="ELE")
    invite = Invite.objects.create(
        email="a99999@escola.example",
        role="student",
        target_role="student",
        status=Invite.STATUS_PENDING,
        token_hash=Invite.hash_token("tok-accept"),
        expires_at=timezone.now() + timedelta(days=7),
        scope_course=course,
        scope_school_year="2025/2026",
        meta={
            "course_id": str(course.id),
            "course_name": course.name,
            "class_group": "A",
            "school_year": "2025/2026", "curricular_year": 2,
            "process_number": "99999",
        },
    )
    user = User.objects.create_user(
        username="student99999",
        email="a99999@escola.example",
        password="pass1234",
        role="student",
    )
    client = APIClient()
    client.force_authenticate(user)

    first = client.post("/api/invites/accept/", {"token": "tok-accept"}, format="json")
    second = client.post("/api/invites/accept/", {"token": "tok-accept"}, format="json")
    assert first.status_code == status.HTTP_200_OK
    assert second.status_code == status.HTTP_200_OK
    assert StudentProfile.objects.filter(user=user).count() == 1
    invite.refresh_from_db()
    assert invite.status == Invite.STATUS_ACCEPTED
    assert invite.accepted_by_id == user.id


@pytest.mark.django_db
def test_accept_rejects_email_mismatch_and_inactive_states():
    invite = Invite.objects.create(
        email="a22222@escola.example",
        role="student",
        target_role="student",
        status=Invite.STATUS_REVOKED,
        token_hash=Invite.hash_token("tok-rev"),
        expires_at=timezone.now() + timedelta(days=7),
    )
    user = User.objects.create_user(
        username="other",
        email="other@escola.example",
        password="pass1234",
        role="student",
    )
    client = APIClient()
    client.force_authenticate(user)

    mismatch = client.post("/api/invites/accept/", {"token": "tok-rev"}, format="json")
    assert mismatch.status_code == status.HTTP_403_FORBIDDEN

    user.email = "a22222@escola.example"
    user.save(update_fields=["email"])
    revoked = client.post("/api/invites/accept/", {"token": "tok-rev"}, format="json")
    assert revoked.status_code == status.HTTP_400_BAD_REQUEST

    invite.status = Invite.STATUS_PENDING
    invite.expires_at = timezone.now() - timedelta(minutes=1)
    invite.save(update_fields=["status", "expires_at"])
    expired = client.post("/api/invites/accept/", {"token": "tok-rev"}, format="json")
    assert expired.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
@patch("users.invite_views.send_student_invite_email")
def test_bulk_send_handles_duplicates_gracefully(_send_email):
    director, director_profile = _make_director("bulk@escola.example")
    course = Course.objects.create(name="TIS", code="TIS")
    _grant_course(director_profile, course)
    school_year = SchoolYear.objects.get(code="2025/2026")
    cg = _ensure_class_group(course, school_year=school_year, code="11A")

    client = APIClient()
    client.force_authenticate(director)
    rows = [
        {
            "email": "a33333@escola.example",
            "meta": {"course_id": str(course.id), "class_group_id": cg.id, "school_year": "2025/2026", "curricular_year": 2, "nif": "123456789"},
        },
        {
            "email": "a33333@escola.example",
            "meta": {"course_id": str(course.id), "class_group_id": cg.id, "school_year": "2025/2026", "curricular_year": 2, "nif": "123456789"},
        },
    ]
    resp = client.post("/api/invites/bulk/send", {"rows": rows}, format="json")
    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["created"] == 1
    assert len(resp.data["already_exists"]) == 1


@pytest.mark.django_db
@patch("users.invite_views.send_student_invite_email")
@override_settings(INVITE_RESEND_COOLDOWN_SECONDS=300)
def test_resend_immediately_returns_cooldown_conflict(_send_email):
    director, director_profile = _make_director("cooldown@escola.example")
    course = Course.objects.create(name="TIS", code="TIS")
    _grant_course(director_profile, course)
    invite = Invite.objects.create(
        email="a77777@escola.example",
        role="student",
        target_role="student",
        status=Invite.STATUS_PENDING,
        token_hash=Invite.hash_token("tok-cooldown"),
        expires_at=timezone.now() + timedelta(days=7),
        created_by=director,
        scope_course=course,
        scope_school_year="2025/2026",
        sent_at=timezone.now(),
        meta={"course_id": str(course.id), "school_year": "2025/2026", "curricular_year": 2},
    )

    client = APIClient()
    client.force_authenticate(director)
    resp = client.post(reverse("invites-resend", args=[invite.id]))
    assert resp.status_code == status.HTTP_409_CONFLICT
    payload = resp.data.get("error", {})
    fields = payload.get("fields", {})
    assert payload.get("code") == "invite_resend_cooldown"
    assert fields.get("cooldown_seconds")
    assert fields.get("retry_after_seconds")
    assert fields.get("last_sent_at")


@pytest.mark.django_db
@patch("users.invite_views.send_student_invite_email")
@override_settings(INVITE_RESEND_COOLDOWN_SECONDS=60)
def test_resend_after_cooldown_succeeds(_send_email):
    director, director_profile = _make_director("cooldownok@escola.example")
    course = Course.objects.create(name="ENG", code="ENG")
    _grant_course(director_profile, course)
    invite = Invite.objects.create(
        email="a88888@escola.example",
        role="student",
        target_role="student",
        status=Invite.STATUS_PENDING,
        token_hash=Invite.hash_token("tok-cooldown-ok"),
        expires_at=timezone.now() + timedelta(days=7),
        created_by=director,
        scope_course=course,
        scope_school_year="2025/2026",
        sent_at=timezone.now() - timedelta(seconds=61),
        meta={"course_id": str(course.id), "school_year": "2025/2026", "curricular_year": 2},
    )

    client = APIClient()
    client.force_authenticate(director)
    resp = client.post(reverse("invites-resend", args=[invite.id]))
    assert resp.status_code == status.HTTP_200_OK
    invite.refresh_from_db()
    assert invite.resend_count == 1


@pytest.mark.django_db
@patch("users.invite_views.send_student_invite_email")
def test_resend_reactivates_inactive_invite(_send_email):
    director, director_profile = _make_director("reactivate@escola.example")
    course = Course.objects.create(name="INF", code="INF")
    _grant_course(director_profile, course)
    old_expiry = timezone.now() - timedelta(days=2)
    invite = Invite.objects.create(
        email="a10101@escola.example",
        role="student",
        target_role="student",
        status=Invite.STATUS_EXPIRED,
        token_hash=Invite.hash_token("tok-expired"),
        expires_at=old_expiry,
        created_by=director,
        scope_course=course,
        scope_school_year="2025/2026",
        sent_at=timezone.now() - timedelta(days=8),
        meta={"course_id": str(course.id), "school_year": "2025/2026", "curricular_year": 2},
    )

    client = APIClient()
    client.force_authenticate(director)
    resp = client.post(reverse("invites-resend", args=[invite.id]))

    assert resp.status_code == status.HTTP_200_OK
    invite.refresh_from_db()
    assert invite.status == Invite.STATUS_PENDING
    assert invite.resend_count == 1
    assert invite.expires_at > timezone.now()
    assert invite.error_reason == ""


@pytest.mark.django_db
@patch("users.invite_views.send_student_invite_email")
def test_resend_inactive_invite_conflicts_when_active_invite_exists(_send_email):
    director, director_profile = _make_director("reactivate-conflict@escola.example")
    course = Course.objects.create(name="QA", code="QA")
    _grant_course(director_profile, course)

    Invite.objects.create(
        email="a20202@escola.example",
        role="student",
        target_role="student",
        status=Invite.STATUS_PENDING,
        token_hash=Invite.hash_token("tok-active"),
        expires_at=timezone.now() + timedelta(days=7),
        created_by=director,
        scope_course=course,
        scope_school_year="2025/2026",
        sent_at=timezone.now() - timedelta(minutes=10),
        meta={"course_id": str(course.id), "school_year": "2025/2026", "curricular_year": 2},
    )
    stale_invite = Invite.objects.create(
        email="a20202@escola.example",
        role="student",
        target_role="student",
        status=Invite.STATUS_FAILED,
        token_hash=Invite.hash_token("tok-stale"),
        expires_at=timezone.now() - timedelta(days=1),
        created_by=director,
        scope_course=course,
        scope_school_year="2025/2026",
        sent_at=timezone.now() - timedelta(days=2),
        meta={"course_id": str(course.id), "school_year": "2025/2026", "curricular_year": 2},
    )

    client = APIClient()
    client.force_authenticate(director)
    resp = client.post(reverse("invites-resend", args=[stale_invite.id]))

    assert resp.status_code == status.HTTP_409_CONFLICT
    assert "invite" in resp.data


@pytest.mark.django_db
def test_delete_inactive_invite_succeeds():
    director, director_profile = _make_director("delete@escola.example")
    course = Course.objects.create(name="ARQ", code="ARQ")
    _grant_course(director_profile, course)
    invite = Invite.objects.create(
        email="a30303@escola.example",
        role="student",
        target_role="student",
        status=Invite.STATUS_FAILED,
        token_hash=Invite.hash_token("tok-delete"),
        expires_at=timezone.now() - timedelta(days=1),
        created_by=director,
        scope_course=course,
        scope_school_year="2025/2026",
        meta={"course_id": str(course.id), "school_year": "2025/2026", "curricular_year": 2},
    )

    client = APIClient()
    client.force_authenticate(director)
    resp = client.delete(reverse("invites-delete", args=[invite.id]))

    assert resp.status_code == status.HTTP_204_NO_CONTENT
    assert not Invite.objects.filter(id=invite.id).exists()


@pytest.mark.django_db
def test_delete_pending_invite_returns_error():
    director, director_profile = _make_director("delete-pending@escola.example")
    course = Course.objects.create(name="MKT", code="MKT")
    _grant_course(director_profile, course)
    invite = Invite.objects.create(
        email="a40404@escola.example",
        role="student",
        target_role="student",
        status=Invite.STATUS_PENDING,
        token_hash=Invite.hash_token("tok-delete-pending"),
        expires_at=timezone.now() + timedelta(days=7),
        created_by=director,
        scope_course=course,
        scope_school_year="2025/2026",
        meta={"course_id": str(course.id), "school_year": "2025/2026", "curricular_year": 2},
    )

    client = APIClient()
    client.force_authenticate(director)
    resp = client.delete(reverse("invites-delete", args=[invite.id]))

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
