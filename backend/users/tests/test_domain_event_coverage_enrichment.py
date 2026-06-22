from datetime import date, timedelta

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from users.models import (
    CompanyCourse,
    CompanyProfile,
    Course,
    DirectorCourse,
    DirectorProfile,
    DomainEvent,
    Invite,
    SchoolYear,
    User,
)


def _mk_user(username: str, email: str, role: str) -> User:
    return User.objects.create_user(username=username, email=email, password="pass", role=role)


@pytest.mark.django_db
def test_invite_accept_creates_domain_event():
    actor = _mk_user("student_accept", "student_accept@escola.example", "student")
    course = Course.objects.create(name="TIS", code="TIS")
    Invite.objects.create(
        email=actor.email,
        role="student",
        target_role="student",
        status=Invite.STATUS_PENDING,
        token_hash=Invite.hash_token("tok-accept-evt"),
        expires_at=timezone.now() + timedelta(days=7),
        scope_course=course,
        scope_school_year="2025/2026",
        meta={"course_id": str(course.id), "school_year": "2025/2026"},
    )

    client = APIClient()
    client.force_authenticate(actor)
    before = DomainEvent.objects.filter(event_type="invite_accepted").count()
    resp = client.post("/api/invites/accept/", {"token": "tok-accept-evt"}, format="json")
    assert resp.status_code == status.HTTP_200_OK

    event = DomainEvent.objects.filter(event_type="invite_accepted").order_by("-occurred_at").first()
    assert event is not None
    assert DomainEvent.objects.filter(event_type="invite_accepted").count() == before + 1
    assert event.actor_id == actor.id
    assert event.entity_type == "Invite"
    assert event.metadata.get("invited_email") == actor.email
    assert event.metadata.get("target_role") == "student"


@pytest.mark.django_db
def test_invite_accept_failure_does_not_create_domain_event():
    Invite.objects.create(
        email="expected@escola.example",
        role="student",
        target_role="student",
        status=Invite.STATUS_PENDING,
        token_hash=Invite.hash_token("tok-fail-evt"),
        expires_at=timezone.now() + timedelta(days=7),
    )
    wrong_actor = _mk_user("student_wrong", "other@escola.example", "student")
    client = APIClient()
    client.force_authenticate(wrong_actor)

    before = DomainEvent.objects.filter(event_type="invite_accepted").count()
    resp = client.post("/api/invites/accept/", {"token": "tok-fail-evt"}, format="json")
    assert resp.status_code == status.HTTP_403_FORBIDDEN
    assert DomainEvent.objects.filter(event_type="invite_accepted").count() == before


@pytest.mark.django_db
def test_invite_revoke_creates_domain_event():
    director = _mk_user("dir_revoke_evt", "dir_revoke_evt@escola.example", "director")
    director_profile = DirectorProfile.objects.create(user=director)
    course = Course.objects.create(name="GPSI", code="GPSI")
    DirectorCourse.objects.create(director=director_profile, course=course, is_active=True)
    invite = Invite.objects.create(
        email="a12345@escola.example",
        role="student",
        target_role="student",
        status=Invite.STATUS_PENDING,
        token_hash=Invite.hash_token("tok-revoke-evt"),
        expires_at=timezone.now() + timedelta(days=7),
        scope_course=course,
        scope_school_year="2025/2026",
        created_by=director,
        meta={"course_id": str(course.id), "school_year": "2025/2026"},
    )

    client = APIClient()
    client.force_authenticate(director)
    before = DomainEvent.objects.filter(event_type="invite_revoked").count()
    resp = client.post(f"/api/invites/{invite.id}/revoke/")
    assert resp.status_code == status.HTTP_200_OK

    event = DomainEvent.objects.filter(event_type="invite_revoked").order_by("-occurred_at").first()
    assert event is not None
    assert DomainEvent.objects.filter(event_type="invite_revoked").count() == before + 1
    assert event.actor_id == director.id
    assert event.entity_type == "Invite"
    assert event.metadata.get("invite_id") == str(invite.id)
    assert event.metadata.get("target_role") == "student"


@pytest.mark.django_db
def test_invite_revoke_failure_does_not_create_domain_event():
    director = _mk_user("dir_revoke_fail", "dir_revoke_fail@escola.example", "director")
    director_profile = DirectorProfile.objects.create(user=director)
    course = Course.objects.create(name="ENG", code="ENG")
    DirectorCourse.objects.create(director=director_profile, course=course, is_active=True)
    invite = Invite.objects.create(
        email="a99999@escola.example",
        role="student",
        target_role="student",
        status=Invite.STATUS_REVOKED,
        token_hash=Invite.hash_token("tok-revoke-fail"),
        expires_at=timezone.now() + timedelta(days=7),
        scope_course=course,
        scope_school_year="2025/2026",
        created_by=director,
        meta={"course_id": str(course.id), "school_year": "2025/2026"},
    )

    client = APIClient()
    client.force_authenticate(director)
    before = DomainEvent.objects.filter(event_type="invite_revoked").count()
    resp = client.post(f"/api/invites/{invite.id}/revoke/")
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert DomainEvent.objects.filter(event_type="invite_revoked").count() == before


@pytest.mark.django_db
def test_company_validation_creates_domain_event():
    year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    super_director = _mk_user("super_company_evt", "super_company_evt@escola.example", "super_director")
    director = _mk_user("dir_company_evt", "dir_company_evt@escola.example", "director")
    director_profile = DirectorProfile.objects.create(user=director)
    course = Course.objects.create(name="TIS", code="TIS")
    DirectorCourse.objects.create(director=director_profile, course=course, school_year=year, is_active=True)

    company_user = _mk_user("company_evt", "company_evt@example.com", "company")
    profile = CompanyProfile.objects.create(
        user=company_user,
        nif="509777777",
        nome_empresa="Empresa EVT",
        status=CompanyProfile.STATUS_PENDING,
        tipo_validacao="manual",
    )
    CompanyCourse.objects.create(company=profile, course=course, is_active=True)

    client = APIClient()
    client.force_authenticate(super_director)
    before = DomainEvent.objects.filter(event_type="company_validated").count()
    resp = client.patch(f"/companies/validate/{profile.pk}/", {"status": "APPROVED"}, format="json")
    assert resp.status_code == status.HTTP_200_OK

    event = DomainEvent.objects.filter(event_type="company_validated").order_by("-occurred_at").first()
    assert event is not None
    assert DomainEvent.objects.filter(event_type="company_validated").count() == before + 1
    assert event.actor_id == super_director.id
    assert event.entity_type == "CompanyProfile"
    assert event.entity_id == str(profile.pk)
    assert event.metadata.get("from_status") == CompanyProfile.STATUS_PENDING
    assert event.metadata.get("to_status") == CompanyProfile.STATUS_APPROVED


@pytest.mark.django_db
def test_company_validation_forbidden_does_not_create_domain_event():
    company_user = _mk_user("company_forbidden", "company_forbidden@example.com", "company")
    profile = CompanyProfile.objects.create(
        user=company_user,
        nif="509888888",
        nome_empresa="Empresa Forbidden",
        status=CompanyProfile.STATUS_PENDING,
        tipo_validacao="manual",
    )
    student = _mk_user("student_forbidden", "student_forbidden@escola.example", "student")
    client = APIClient()
    client.force_authenticate(student)

    before = DomainEvent.objects.filter(event_type="company_validated").count()
    resp = client.patch(f"/companies/validate/{profile.pk}/", {"status": "APPROVED"}, format="json")
    assert resp.status_code == status.HTTP_403_FORBIDDEN
    assert DomainEvent.objects.filter(event_type="company_validated").count() == before
