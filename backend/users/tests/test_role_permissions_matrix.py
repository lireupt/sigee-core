import uuid

import pytest
from rest_framework import status
from rest_framework.test import APIClient
from django.test import override_settings

from users.models import (
    ClassGroup,
    Course,
    CurricularYear,
    DirectorCourse,
    DirectorProfile,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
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


def _make_user(role):
    return User.objects.create_user(
        username=f"{role}_{uuid.uuid4().hex[:6]}",
        email=f"{role}_{uuid.uuid4().hex[:6]}@example.com",
        password="pass1234",
        role=role,
    )


def _link_super_director_to_course(super_director, course, school_year=None):
    school_year = school_year or SchoolYear.objects.filter(status=SchoolYear.STATUS_ACTIVE).first()
    if school_year is None:
        school_year = SchoolYear.objects.create(
            code=f"SY_{uuid.uuid4().hex[:6]}",
            starts_on="2025-09-01",
            ends_on="2026-07-31",
            status=SchoolYear.STATUS_PLANNED,
        )
    group = OperationalGroup.objects.create(
        name=f"Grupo {course.code}",
        is_active=True,
    )
    OperationalGroupMembership.objects.create(
        group=group,
        user=super_director,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    OperationalGroupCourse.objects.create(group=group, course=course)
    return group


@pytest.mark.django_db
@pytest.mark.parametrize(
    "user_role,invite_role,expected_status",
    [
        ("director", "student", status.HTTP_201_CREATED),
        ("super_director", "student", status.HTTP_201_CREATED),
        ("super_director", "director", status.HTTP_410_GONE),
        ("director", "director", status.HTTP_410_GONE),
        ("company", "student", status.HTTP_403_FORBIDDEN),
        ("student", "student", status.HTTP_403_FORBIDDEN),
    ],
)
def test_invitation_create_role_matrix(user_role, invite_role, expected_status):
    user = _make_user(user_role)
    client = APIClient()
    client.force_authenticate(user)

    if invite_role == "student":
        course = Course.objects.create(name="TIS", code="TIS")
        school_year, _ = SchoolYear.objects.get_or_create(
            code="2025/2026",
            defaults={
                "starts_on": "2025-09-01",
                "ends_on": "2026-07-31",
                "status": SchoolYear.STATUS_ACTIVE,
            },
        )
        CurricularYear.objects.update_or_create(
            value=2,
            defaults={"label": "2.º ano", "ordering": 2, "is_active": True},
        )
        class_group = ClassGroup.objects.create(
            school_year=school_year,
            course=course,
            curricular_year=2,
            code="12A",
            label="2.º 12A",
        )
        if user_role == "director":
            from tests.helpers.director_scope import assign_director_to_course

            DirectorProfile.objects.create(user=user)
            assign_director_to_course(
                user,
                course,
                school_year=school_year,
                curricular_year=2,
                class_group=class_group,
            )
        if user_role == "super_director":
            _link_super_director_to_course(user, course, school_year)
        payload = {
            "email": f"a{str(uuid.uuid4().int)[:5]}@escola.example",
            "role": "student",
            "meta": {
                "course_id": str(course.id),
                "class_group_id": class_group.id,
                "school_year": "2025/2026",
                "curricular_year": 2,
                "nif": "123456789",
            },
        }
        resp = client.post("/api/invites/", payload, format="json")
        assert resp.status_code == expected_status
        return

    with override_settings(LEGACY_INVITES_ENABLED=True):
        email = "joao.silva@escola.example" if invite_role == "director" else f"invite_{uuid.uuid4().hex[:6]}@escola.example"
        payload = {"email": email, "role": invite_role}
        resp = client.post("/api/invitations/", payload, format="json")
        assert resp.status_code == expected_status


@pytest.mark.django_db
@pytest.mark.parametrize(
    "user_role,expected_status",
    [
        ("director", status.HTTP_201_CREATED),
        ("super_director", status.HTTP_201_CREATED),
        ("company", status.HTTP_403_FORBIDDEN),
        ("student", status.HTTP_403_FORBIDDEN),
    ],
)
def test_company_invitation_create_role_matrix(user_role, expected_status):
    with override_settings(LEGACY_INVITES_ENABLED=True, FRONTEND_BASE_URL="http://localhost:5173"):
        SchoolYear.objects.create(
            code=f"ACTIVE_{uuid.uuid4().hex[:6]}",
            starts_on="2025-09-01",
            ends_on="2026-07-31",
            status=SchoolYear.STATUS_ACTIVE,
        )
        user = _make_user(user_role)
        client = APIClient()
        client.force_authenticate(user)
        payload = {"email": f"company_invite_{uuid.uuid4().hex[:6]}@example.com"}
        if user_role == "director":
            from tests.helpers.director_scope import assign_director_to_course

            DirectorProfile.objects.create(user=user)
            course = Course.objects.create(name="TIS", code="TIS")
            active_year = SchoolYear.objects.filter(status=SchoolYear.STATUS_ACTIVE).order_by("-starts_on").first()
            assign_director_to_course(
                user,
                course,
                school_year=active_year,
                curricular_year=2,
                class_group_code=f"2A-{course.code}",
            )
            payload["courses"] = [course.id]
        if user_role == "super_director":
            course = Course.objects.create(name="TIS", code="TIS")
            _link_super_director_to_course(user, course, SchoolYear.objects.filter(status=SchoolYear.STATUS_ACTIVE).first())
            payload["courses"] = [course.id]
        resp = client.post("/api/invitations/company/", payload, format="json")
        assert resp.status_code == expected_status


@pytest.mark.django_db
@pytest.mark.parametrize(
    "user_role,expected_status",
    [
        ("company", status.HTTP_200_OK),
        ("director", status.HTTP_403_FORBIDDEN),
        ("super_director", status.HTTP_403_FORBIDDEN),
        ("student", status.HTTP_403_FORBIDDEN),
    ],
)
def test_company_me_role_matrix(user_role, expected_status):
    user = _make_user(user_role)
    client = APIClient()
    client.force_authenticate(user)
    resp = client.get("/api/company/me/")
    assert resp.status_code == expected_status
