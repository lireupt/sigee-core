import pytest
from rest_framework import status
from django.test import override_settings
from rest_framework.test import APIClient

from users.models import User, Invitation, Course, InvitationCourse, DirectorProfile, DirectorCourse


@pytest.fixture(autouse=True)
def escola_school_domain(monkeypatch):
    """Pin school-domain config to escola.example for this module."""
    monkeypatch.setenv("SIGEE_SCHOOL_EMAIL_DOMAIN", "escola.example")
    monkeypatch.setenv("SIGEE_STUDENT_EMAIL_TEMPLATE", "a{process_number}@escola.example")
    monkeypatch.setenv("SIGEE_STUDENT_EMAIL_REGEX", r"^a(?P<process_number>\d+)@escola.example$")
    monkeypatch.setenv("SIGEE_DIRECTOR_EMAIL_REGEX", r"^[a-z]+(?:\.[a-z]+)+@escola.example$")
    monkeypatch.setenv("SIGEE_TECHNICIAN_EMAIL_REGEX", r"^[a-z]+(?:-[a-z]+)+@escola.example$")
    monkeypatch.delenv("AUTH_ALLOWED_EMAIL_DOMAINS", raising=False)


@pytest.mark.django_db
def test_student_invite_rejects_non_student_pattern():
    director = User.objects.create_user(username="dir", email="dir@escola.example", role="director", password="pass")
    director_profile = DirectorProfile.objects.create(user=director)
    course = Course.objects.create(name="TIS", code="TIS")
    DirectorCourse.objects.create(director=director_profile, course=course, is_active=True)
    client = APIClient()
    client.force_authenticate(director)

    payload = {
        "email": "joao.silva@escola.example",
        "role": "student",
        "meta": {"course_id": str(course.id), "class_group": "12A", "school_year": "2025/2026"},
    }
    resp = client.post("/api/invites/", payload, format="json")
    assert resp.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
@override_settings(LEGACY_INVITES_ENABLED=True)
def test_course_director_invite_rejects_student_pattern():
    admin = User.objects.create_superuser(username="admin", email="admin@escola.example", password="pass")
    client = APIClient()
    client.force_authenticate(admin)

    resp = client.post(
        "/api/invitations/",
        {"email": "a12345@escola.example", "target_role": "course_director"},
        format="json",
    )
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert resp.data.get("code") == "invalid_email_pattern_for_role"


@pytest.mark.django_db
@override_settings(LEGACY_INVITES_ENABLED=True)
def test_staff_technician_email_pattern():
    admin = User.objects.create_superuser(username="admin2", email="admin2@escola.example", password="pass")
    client = APIClient()
    client.force_authenticate(admin)

    ok = client.post(
        "/api/invitations/",
        {"email": "joao.silva@escola.example", "target_role": "staff_technician"},
        format="json",
    )
    assert ok.status_code == status.HTTP_201_CREATED

    bad = client.post(
        "/api/invitations/",
        {"email": "a12345@escola.example", "target_role": "staff_technician"},
        format="json",
    )
    assert bad.status_code == status.HTTP_400_BAD_REQUEST
    assert bad.data.get("code") == "invalid_email_pattern_for_role"


@pytest.mark.django_db
@override_settings(LEGACY_INVITES_ENABLED=True)
def test_director_cannot_invite_course_director():
    director = User.objects.create_user(username="dir2", email="dir2@escola.example", role="director", password="pass")
    client = APIClient()
    client.force_authenticate(director)

    resp = client.post(
        "/api/invitations/",
        {"email": "ana.santos@escola.example", "target_role": "course_director"},
        format="json",
    )
    assert resp.status_code == status.HTTP_410_GONE
    assert resp.data.get("code") == "legacy_invite_disabled"


@pytest.mark.django_db
@override_settings(LEGACY_INVITES_ENABLED=True)
def test_admin_can_invite_course_director_with_courses():
    admin = User.objects.create_superuser(username="admin3", email="admin3@escola.example", password="pass")
    course = Course.objects.create(name="TIS", code="TIS")
    client = APIClient()
    client.force_authenticate(admin)

    resp = client.post(
        "/api/invitations/",
        {
            "email": "ana.santos@escola.example",
            "target_role": "course_director",
            "courses": [course.id],
        },
        format="json",
    )
    assert resp.status_code == status.HTTP_201_CREATED
    invitation = Invitation.objects.get(email="ana.santos@escola.example")
    assert InvitationCourse.objects.filter(invitation=invitation, course=course).exists()


@pytest.mark.django_db
@override_settings(LEGACY_INVITES_ENABLED=True)
def test_super_director_cannot_create_legacy_invite_even_when_enabled():
    super_director = User.objects.create_user(
        username="sup3", email="sup3@escola.example", role="super_director", password="pass"
    )
    client = APIClient()
    client.force_authenticate(super_director)

    resp = client.post(
        "/api/invitations/",
        {"email": "ana.santos@escola.example", "target_role": "course_director"},
        format="json",
    )
    assert resp.status_code == status.HTTP_410_GONE
    assert resp.data.get("code") == "legacy_invite_disabled"


@pytest.mark.django_db
def test_legacy_student_invite_disabled_by_default():
    super_director = User.objects.create_user(
        username="sup4", email="sup4@escola.example", role="super_director", password="pass"
    )
    client = APIClient()
    client.force_authenticate(super_director)

    resp = client.post(
        "/api/invitations/",
        {"email": "a99999@escola.example", "target_role": "student"},
        format="json",
    )
    assert resp.status_code == status.HTTP_410_GONE
    assert resp.data.get("code") == "legacy_invite_disabled"
