"""Director-origin company-tutor invites — Phase 8.

Covers `/api/director/company-tutor-invites/` (list/create/retrieve/resend/
revoke) and the cross-cutting rules:
- scope enforcement (director/super director),
- enable-tutors confirmation gate,
- company-side visibility of director-originated invites,
- acceptance fan-out (company + director notifications + audit).
"""

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from users.models import (
    CompanyCourse,
    CompanyCourseScope,
    CompanyLocation,
    CompanyProfile,
    CompanyTutor,
    Course,
    Invite,
    Notification,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
    User,
)


def _mk_active_school_year(code="2025/2026"):
    return SchoolYear.objects.create(
        code=code,
        starts_on="2025-09-01",
        ends_on="2026-07-31",
        status=SchoolYear.STATUS_ACTIVE,
    )


def _link_director(director, course):
    from tests.helpers.director_scope import assign_director_to_course

    active_year = SchoolYear.objects.filter(status=SchoolYear.STATUS_ACTIVE).order_by("-starts_on").first()
    return assign_director_to_course(
        director,
        course,
        school_year=active_year,
        curricular_year=2,
        class_group_code=f"2A-{course.code}",
        group_name=f"Grupo Diretor {course.code}",
    )


def _link_super_director(super_director, course):
    group = OperationalGroup.objects.create(
        name=f"Grupo SD {course.code}", is_active=True
    )
    OperationalGroupMembership.objects.create(
        group=group,
        user=super_director,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    OperationalGroupCourse.objects.create(group=group, course=course)
    return group


def _mk_company(
    name="Empresa Pestana",
    nif="123456789",
    course=None,
    school_year=None,
    uses_tutors=False,
    status_value=CompanyProfile.STATUS_APPROVED,
):
    owner = User.objects.create_user(
        username=name.replace(" ", "_").lower(),
        email=f"{name.replace(' ', '_').lower()}@example.com",
        password="pass1234",
        role="company",
    )
    profile = CompanyProfile.objects.create(
        user=owner,
        nif=nif,
        legal_name=name,
        status=status_value,
        uses_tutors=uses_tutors,
    )
    if course is not None:
        CompanyCourse.objects.create(company=profile, course=course, is_active=True)
        if school_year is not None:
            CompanyCourseScope.objects.create(
                company=profile,
                course=course,
                school_year=school_year,
                is_active=True,
            )
    return profile, owner


def _error_fields(response):
    payload = response.data
    if isinstance(payload, dict) and "error" in payload and isinstance(payload["error"], dict):
        return payload["error"].get("fields", {}) or {}
    return payload if isinstance(payload, dict) else {}


def _mk_director():
    return User.objects.create_user(
        username="dc",
        email="dc@aesilves.pt",
        password="pass",
        role="director",
        first_name="Hélder",
        last_name="Oliveira",
    )


@pytest.mark.django_db
def test_director_can_invite_tutor_for_company_in_scope_with_confirm():
    year = _mk_active_school_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _mk_director()
    _link_director(director, course)
    company, _ = _mk_company(course=course, school_year=year)

    client = APIClient()
    client.force_authenticate(user=director)

    resp = client.post(
        "/api/director/company-tutor-invites/",
        {
            "company_id": company.id,
            "email": "tutor@example.com",
            "first_name": "Manuel",
            "last_name": "Silva",
            "phone": "+351 910 000 000",
            "position": "Chefe de turno",
            "confirm_enable_tutors": True,
        },
        format="json",
    )

    assert resp.status_code == status.HTTP_201_CREATED, resp.data
    assert resp.data["invited_by_role"] == "company_director"
    assert resp.data["invited_by_name"]
    invite = Invite.objects.get(pk=resp.data["id"])
    assert invite.meta["company_id"] == company.id
    assert invite.meta["invited_by_role"] == "company_director"

    company.refresh_from_db()
    assert company.uses_tutors is True

    # Institutional company received a notification
    assert Notification.objects.filter(
        type="company_tutor_invited_by_director",
        recipient=company.user,
    ).exists()
    assert Notification.objects.filter(
        type="company_tutoring_enabled_by_director",
        recipient=company.user,
    ).exists()


@pytest.mark.django_db
def test_director_create_without_confirm_when_uses_tutors_false_returns_400():
    year = _mk_active_school_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _mk_director()
    _link_director(director, course)
    company, _ = _mk_company(course=course, school_year=year)

    client = APIClient()
    client.force_authenticate(user=director)

    resp = client.post(
        "/api/director/company-tutor-invites/",
        {
            "company_id": company.id,
            "email": "tutor@example.com",
            "first_name": "Manuel",
            "last_name": "Silva",
            "phone": "+351 910",
            "position": "Chefe",
        },
        format="json",
    )
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "confirm_enable_tutors" in _error_fields(resp)
    company.refresh_from_db()
    assert company.uses_tutors is False
    assert not Invite.objects.filter(email="tutor@example.com").exists()


@pytest.mark.django_db
def test_director_does_not_re_enable_tutors_when_already_active():
    year = _mk_active_school_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _mk_director()
    _link_director(director, course)
    company, _ = _mk_company(course=course, school_year=year, uses_tutors=True)

    client = APIClient()
    client.force_authenticate(user=director)

    resp = client.post(
        "/api/director/company-tutor-invites/",
        {
            "company_id": company.id,
            "email": "tutor2@example.com",
            "first_name": "Maria",
            "last_name": "Carolina",
            "phone": "+351 910",
            "position": "Chefe de unidade",
        },
        format="json",
    )
    assert resp.status_code == status.HTTP_201_CREATED, resp.data
    company.refresh_from_db()
    assert company.uses_tutors is True
    # No "tutoring enabled" notification should fire when already True
    assert not Notification.objects.filter(
        type="company_tutoring_enabled_by_director"
    ).exists()


@pytest.mark.django_db
def test_director_cannot_invite_tutor_for_company_outside_scope():
    year = _mk_active_school_year()
    in_scope_course = Course.objects.create(name="TIS", code="TIS")
    other_course = Course.objects.create(name="ENG", code="ENG")
    director = _mk_director()
    _link_director(director, in_scope_course)
    # The other_course director does NOT link this director. The company is
    # only scoped to other_course.
    company, _ = _mk_company(course=other_course, school_year=year)

    client = APIClient()
    client.force_authenticate(user=director)

    resp = client.post(
        "/api/director/company-tutor-invites/",
        {
            "company_id": company.id,
            "email": "tutor@example.com",
            "first_name": "Manuel",
            "last_name": "Silva",
            "phone": "+351 910",
            "position": "Chefe",
            "confirm_enable_tutors": True,
        },
        format="json",
    )
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "company_id" in _error_fields(resp)


@pytest.mark.django_db
def test_director_cannot_invite_without_company():
    year = _mk_active_school_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _mk_director()
    _link_director(director, course)

    client = APIClient()
    client.force_authenticate(user=director)

    resp = client.post(
        "/api/director/company-tutor-invites/",
        {
            "email": "tutor@example.com",
            "first_name": "Manuel",
            "last_name": "Silva",
            "phone": "+351 910",
            "position": "Chefe",
            "confirm_enable_tutors": True,
        },
        format="json",
    )
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "company_id" in _error_fields(resp)


@pytest.mark.django_db
def test_director_cannot_invite_for_pending_company():
    year = _mk_active_school_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _mk_director()
    _link_director(director, course)
    company, _ = _mk_company(
        course=course,
        school_year=year,
        status_value=CompanyProfile.STATUS_PENDING,
    )

    client = APIClient()
    client.force_authenticate(user=director)

    resp = client.post(
        "/api/director/company-tutor-invites/",
        {
            "company_id": company.id,
            "email": "tutor@example.com",
            "first_name": "Manuel",
            "last_name": "Silva",
            "phone": "+351 910",
            "position": "Chefe",
            "confirm_enable_tutors": True,
        },
        format="json",
    )
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "company_id" in _error_fields(resp)


@pytest.mark.django_db
def test_director_invite_requires_first_name_last_name_phone_position():
    year = _mk_active_school_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _mk_director()
    _link_director(director, course)
    company, _ = _mk_company(course=course, school_year=year, uses_tutors=True)

    client = APIClient()
    client.force_authenticate(user=director)

    resp = client.post(
        "/api/director/company-tutor-invites/",
        {
            "company_id": company.id,
            "email": "tutor@example.com",
        },
        format="json",
    )
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    fields = _error_fields(resp)
    for field in ("first_name", "last_name", "phone", "position"):
        assert field in fields


@pytest.mark.django_db
def test_director_invite_requires_location_when_company_has_locations():
    year = _mk_active_school_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _mk_director()
    _link_director(director, course)
    company, _ = _mk_company(course=course, school_year=year, uses_tutors=True)
    CompanyLocation.objects.create(company=company, name="Sede", is_active=True)

    client = APIClient()
    client.force_authenticate(user=director)

    resp = client.post(
        "/api/director/company-tutor-invites/",
        {
            "company_id": company.id,
            "email": "tutor@example.com",
            "first_name": "Manuel",
            "last_name": "Silva",
            "phone": "+351 910",
            "position": "Chefe",
        },
        format="json",
    )
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "default_location" in _error_fields(resp)


@pytest.mark.django_db
def test_company_sees_invite_created_by_director():
    year = _mk_active_school_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _mk_director()
    _link_director(director, course)
    company, owner = _mk_company(course=course, school_year=year, uses_tutors=True)

    director_client = APIClient()
    director_client.force_authenticate(user=director)
    director_client.post(
        "/api/director/company-tutor-invites/",
        {
            "company_id": company.id,
            "email": "tutor@example.com",
            "first_name": "Manuel",
            "last_name": "Silva",
            "phone": "+351 910",
            "position": "Chefe",
        },
        format="json",
    )

    company_client = APIClient()
    company_client.force_authenticate(user=owner)
    resp = company_client.get("/api/company/tutor-invites/")
    assert resp.status_code == status.HTTP_200_OK
    invites = resp.data["results"] if isinstance(resp.data, dict) and "results" in resp.data else resp.data
    assert len(invites) == 1
    assert invites[0]["invited_by_role"] == "company_director"
    assert "Hélder" in invites[0]["invited_by_name"] or "Oliveira" in invites[0]["invited_by_name"]


@pytest.mark.django_db
def test_company_can_revoke_director_originated_invite():
    year = _mk_active_school_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _mk_director()
    _link_director(director, course)
    company, owner = _mk_company(course=course, school_year=year, uses_tutors=True)

    director_client = APIClient()
    director_client.force_authenticate(user=director)
    create_resp = director_client.post(
        "/api/director/company-tutor-invites/",
        {
            "company_id": company.id,
            "email": "tutor@example.com",
            "first_name": "Manuel",
            "last_name": "Silva",
            "phone": "+351 910",
            "position": "Chefe",
        },
        format="json",
    )
    invite_id = create_resp.data["id"]

    company_client = APIClient()
    company_client.force_authenticate(user=owner)
    resp = company_client.post(
        f"/api/company/tutor-invites/{invite_id}/revoke/"
    )
    assert resp.status_code == status.HTTP_200_OK
    invite = Invite.objects.get(pk=invite_id)
    assert invite.status == Invite.STATUS_REVOKED


@pytest.mark.django_db
def test_tutor_accept_flow_notifies_company_and_director():
    year = _mk_active_school_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _mk_director()
    _link_director(director, course)
    company, owner = _mk_company(course=course, school_year=year, uses_tutors=True)

    director_client = APIClient()
    director_client.force_authenticate(user=director)
    create_resp = director_client.post(
        "/api/director/company-tutor-invites/",
        {
            "company_id": company.id,
            "email": "tutor@example.com",
            "first_name": "Manuel",
            "last_name": "Silva",
            "phone": "+351 910",
            "position": "Chefe",
        },
        format="json",
    )
    invite_id = create_resp.data["id"]
    invite = Invite.objects.get(pk=invite_id)

    # Reissue a known raw token so we can accept it. Re-encode through resend.
    director_client.post(f"/api/director/company-tutor-invites/{invite_id}/resend/")

    import secrets as _secrets
    raw_token = _secrets.token_urlsafe(32)
    invite.refresh_from_db()
    invite.token_hash = Invite.hash_token(raw_token)
    invite.save(update_fields=["token_hash"])

    public_client = APIClient()
    accept = public_client.post(
        "/api/tutor-invites/accept/",
        {
            "token": raw_token,
            "password": "NewStrongPass123!",
        },
        format="json",
    )
    assert accept.status_code == status.HTTP_201_CREATED, accept.data

    invite.refresh_from_db()
    assert invite.status == Invite.STATUS_ACCEPTED

    tutor_user = User.objects.get(email="tutor@example.com")
    assert tutor_user.role == "company_tutor"
    tutor_profile = CompanyTutor.objects.get(user=tutor_user)
    assert tutor_profile.company_id == company.id

    assert Notification.objects.filter(
        recipient=owner,
        type="company_tutor_activated",
    ).exists()
    assert Notification.objects.filter(
        recipient=director,
        type="company_tutor_accepted_invite",
    ).exists()


@pytest.mark.django_db
def test_director_cannot_create_tutor_email_already_assigned_active():
    year = _mk_active_school_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _mk_director()
    _link_director(director, course)
    company, _ = _mk_company(course=course, school_year=year, uses_tutors=True)

    # Tutor already active on the same company
    existing = User.objects.create_user(
        username="existing_tutor",
        email="taken@example.com",
        password="pass",
        role="company_tutor",
    )
    CompanyTutor.objects.create(user=existing, company=company, is_active=True)

    client = APIClient()
    client.force_authenticate(user=director)

    resp = client.post(
        "/api/director/company-tutor-invites/",
        {
            "company_id": company.id,
            "email": "taken@example.com",
            "first_name": "Manuel",
            "last_name": "Silva",
            "phone": "+351 910",
            "position": "Chefe",
        },
        format="json",
    )
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "email" in _error_fields(resp)


@pytest.mark.django_db
def test_director_invite_list_is_scoped_to_visible_companies():
    year = _mk_active_school_year()
    course_in = Course.objects.create(name="TIS", code="TIS")
    course_out = Course.objects.create(name="ENG", code="ENG")
    director = _mk_director()
    _link_director(director, course_in)

    company_in, _ = _mk_company(name="Empresa A", nif="111111111", course=course_in, school_year=year, uses_tutors=True)
    company_out, _ = _mk_company(name="Empresa B", nif="222222222", course=course_out, school_year=year, uses_tutors=True)

    # Pre-seed an invite for out-of-scope company directly (simulating an
    # invite created by a different DC for an unrelated company).
    Invite.objects.create(
        email="outside@example.com",
        role="company_tutor",
        target_role="company_tutor",
        status=Invite.STATUS_PENDING,
        token_hash="hash_out",
        expires_at=timezone.now() + timedelta(days=7),
        meta={"company_id": company_out.id, "invited_by_role": "company"},
    )

    director_client = APIClient()
    director_client.force_authenticate(user=director)

    # Create one in-scope
    director_client.post(
        "/api/director/company-tutor-invites/",
        {
            "company_id": company_in.id,
            "email": "inside@example.com",
            "first_name": "Manuel",
            "last_name": "Silva",
            "phone": "+351 910",
            "position": "Chefe",
        },
        format="json",
    )

    resp = director_client.get("/api/director/company-tutor-invites/")
    assert resp.status_code == status.HTTP_200_OK
    invites = resp.data["results"] if isinstance(resp.data, dict) and "results" in resp.data else resp.data
    emails = [item["email"] for item in invites]
    assert "inside@example.com" in emails
    assert "outside@example.com" not in emails


@pytest.mark.django_db
def test_company_tutor_role_cannot_use_director_endpoints():
    year = _mk_active_school_year()
    course = Course.objects.create(name="TIS", code="TIS")
    company, _ = _mk_company(course=course, school_year=year, uses_tutors=True)

    tutor_user = User.objects.create_user(
        username="tutor_user",
        email="tutor_user@example.com",
        password="pass",
        role="company_tutor",
    )
    CompanyTutor.objects.create(user=tutor_user, company=company)

    client = APIClient()
    client.force_authenticate(user=tutor_user)

    resp = client.get("/api/director/company-tutor-invites/")
    assert resp.status_code == status.HTTP_403_FORBIDDEN

    create = client.post(
        "/api/director/company-tutor-invites/",
        {
            "company_id": company.id,
            "email": "other@example.com",
            "first_name": "X",
            "last_name": "Y",
            "phone": "1",
            "position": "Z",
        },
        format="json",
    )
    assert create.status_code == status.HTTP_403_FORBIDDEN
