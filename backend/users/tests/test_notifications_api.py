import pytest
from datetime import timedelta
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import Internship, InternshipAssignment
from tests.helpers.director_scope import assign_director_to_course, ensure_class_group
from users.models import (
    CompanyCourseScope,
    CompanyProfile,
    Course,
    DirectorProfile,
    Notification,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    User,
)
from users.services.notification_targets import (
    director_assignment_url,
    director_pending_daily_logs_url,
    director_pending_exceptions_url,
)
from users.services.notification_types import NotificationType
from users.utils.notifications import (
    COMPANY_INVITE_SIGNUP_PENDING,
    COMPANY_ONBOARDING_SUBMITTED_TO_DC,
    COMPANY_REGISTERED_PENDING,
    dispatch_notification,
)


def _school_year(code="2025/2026"):
    return SchoolYear.objects.create(
        code=code,
        starts_on="2025-09-01",
        ends_on="2026-07-31",
        status=SchoolYear.STATUS_ACTIVE,
    )


def _link_super_director_to_courses(super_director, school_year, *courses):
    group = OperationalGroup.objects.create(
        name=f"Grupo {super_director.username}",
        is_active=True,
    )
    OperationalGroupMembership.objects.create(
        group=group,
        user=super_director,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    for course in courses:
        OperationalGroupCourse.objects.create(group=group, course=course)
    return group


def _company_profile(slug, **kwargs):
    user = User.objects.create_user(
        username=f"company_{slug}",
        email=f"company_{slug}@example.com",
        role="company",
        password="pass",
    )
    defaults = {
        "user": user,
        "nif": kwargs.pop("nif", "9" + str(User.objects.count()).zfill(8)),
        "legal_name": f"Empresa {slug}",
        "company_email": f"company_{slug}@example.com",
        "contact_name": "Ana",
        "contact_email": f"ana_{slug}@example.com",
        "status": CompanyProfile.STATUS_PENDING,
    }
    defaults.update(kwargs)
    return CompanyProfile.objects.create(**defaults)


@pytest.mark.django_db
def test_notification_list_only_returns_own_notifications_and_mark_read_flow():
    user_a = User.objects.create_user(username="user_a", email="a@escola.example", role="director", password="pass")
    user_b = User.objects.create_user(username="user_b", email="b@escola.example", role="director", password="pass")
    own = Notification.objects.create(recipient=user_a, type="sample", title="Own", message="own message")
    Notification.objects.create(recipient=user_b, type="sample", title="Other", message="other message")

    client = APIClient()
    client.force_authenticate(user=user_a)

    list_response = client.get("/api/notifications/")
    assert list_response.status_code == status.HTTP_200_OK
    assert list_response.data["count"] == 1
    assert list_response.data["results"][0]["id"] == own.id

    unread_response = client.get("/api/notifications/unread-count/")
    assert unread_response.status_code == status.HTTP_200_OK
    assert unread_response.data["unread_count"] == 1

    read_response = client.post(f"/api/notifications/{own.id}/mark-read/")
    assert read_response.status_code == status.HTTP_200_OK
    own.refresh_from_db()
    assert own.is_read is True

    unread_after = client.get("/api/notifications/unread-count/")
    assert unread_after.data["unread_count"] == 0


@pytest.mark.django_db
def test_notification_api_supports_mark_read_aliases_and_target_url():
    user = User.objects.create_user(username="user_alias", email="alias@escola.example", role="director", password="pass")
    note = Notification.objects.create(
        recipient=user,
        type="sample",
        title="Alias",
        message="alias message",
        link="/director/dashboard",
        metadata={"assignment_id": 123},
    )

    client = APIClient()
    client.force_authenticate(user=user)

    list_response = client.get("/api/notifications/")
    assert list_response.status_code == status.HTTP_200_OK
    assert list_response.data["results"][0]["link"] == "/director/dashboard"
    assert list_response.data["results"][0]["target_url"] == "/director/dashboard"
    assert list_response.data["results"][0]["metadata"] == {"assignment_id": 123}

    read_response = client.post(f"/api/notifications/{note.id}/mark-read/")
    assert read_response.status_code == status.HTTP_200_OK
    assert read_response.data["is_read"] is True

    Notification.objects.create(recipient=user, type="sample", title="Second", message="second")
    mark_all = client.post("/api/notifications/mark-all-read/")
    assert mark_all.status_code == status.HTTP_204_NO_CONTENT
    assert Notification.objects.filter(recipient=user, is_read=False).count() == 0


@pytest.mark.django_db
def test_notification_endpoints_reject_cross_user_access_and_mark_all_read():
    user_a = User.objects.create_user(username="user_a2", email="a2@escola.example", role="student", password="pass")
    user_b = User.objects.create_user(username="user_b2", email="b2@escola.example", role="student", password="pass")
    Notification.objects.create(recipient=user_a, type="sample", title="Own 1", message="one")
    Notification.objects.create(recipient=user_a, type="sample", title="Own 2", message="two")
    foreign = Notification.objects.create(recipient=user_b, type="sample", title="Other", message="other")

    client = APIClient()
    client.force_authenticate(user=user_a)

    foreign_read = client.post(f"/api/notifications/{foreign.id}/mark-read/")
    assert foreign_read.status_code == status.HTTP_404_NOT_FOUND

    mark_all = client.post("/api/notifications/mark-all-read/")
    assert mark_all.status_code == status.HTTP_204_NO_CONTENT
    assert Notification.objects.filter(recipient=user_a, is_read=False).count() == 0
    assert Notification.objects.filter(recipient=user_b, is_read=False).count() == 1


@pytest.mark.django_db
def test_notification_unread_count_is_scoped_to_current_user():
    user = User.objects.create_user(username="user_count", email="count@escola.example", role="student", password="pass")
    other = User.objects.create_user(username="user_count_other", email="count_other@escola.example", role="student", password="pass")
    Notification.objects.create(recipient=user, type="sample", title="Own unread", message="u", is_read=False)
    Notification.objects.create(recipient=user, type="sample", title="Own read", message="r", is_read=True)
    Notification.objects.create(recipient=other, type="sample", title="Foreign unread 1", message="f1", is_read=False)
    Notification.objects.create(recipient=other, type="sample", title="Foreign unread 2", message="f2", is_read=False)

    client = APIClient()
    client.force_authenticate(user=user)

    response = client.get("/api/notifications/unread-count/")
    assert response.status_code == status.HTTP_200_OK
    assert response.data["unread_count"] == 1


@pytest.mark.django_db
def test_notification_list_supports_read_unread_filters_scoped_to_current_user():
    user = User.objects.create_user(username="user_filter", email="filter@escola.example", role="student", password="pass")
    other = User.objects.create_user(username="user_filter_other", email="filter_other@escola.example", role="student", password="pass")
    Notification.objects.create(recipient=user, type="sample", title="Unread", message="u", is_read=False)
    Notification.objects.create(recipient=user, type="sample", title="Read", message="r", is_read=True)
    Notification.objects.create(recipient=user, type="sample", title="Deleted", message="d", is_read=False, deleted_at=timezone.now())
    Notification.objects.create(recipient=other, type="sample", title="Foreign unread", message="fu", is_read=False)
    Notification.objects.create(recipient=other, type="sample", title="Foreign read", message="fr", is_read=True)

    client = APIClient()
    client.force_authenticate(user=user)

    unread = client.get("/api/notifications/", {"is_read": "false"})
    assert unread.status_code == status.HTTP_200_OK
    assert unread.data["count"] == 1
    assert unread.data["results"][0]["title"] == "Unread"
    assert all(item["title"] != "Foreign unread" for item in unread.data["results"])
    assert all(item["title"] != "Deleted" for item in unread.data["results"])

    read = client.get("/api/notifications/", {"is_read": "true"})
    assert read.status_code == status.HTTP_200_OK
    assert read.data["count"] == 1
    assert read.data["results"][0]["title"] == "Read"
    assert all(item["title"] != "Foreign read" for item in read.data["results"])


def _director_assignment_notification_fixture():
    school_year = _school_year("2031/2032")
    course = Course.objects.create(name="Informática", code="INFN")
    director = User.objects.create_user(
        username="notif_scope_director",
        email="notif_scope_director@escola.example",
        role="director",
        password="pass",
    )
    DirectorProfile.objects.get_or_create(user=director)
    class_group = ensure_class_group(course, school_year=school_year, curricular_year=2, code="A")
    operational_assignment = assign_director_to_course(
        director,
        course,
        school_year=school_year,
        curricular_year=2,
        class_group=class_group,
        group_name="Grupo notificações scope",
    )
    student = User.objects.create_user(
        username="notif_scope_student",
        email="notif_scope_student@escola.example",
        role="student",
        password="pass",
    )
    profile = StudentProfile.objects.create(user=student, course=course)
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=school_year,
        course=course,
        curricular_year=2,
        class_group=class_group.code,
        class_group_ref=class_group,
    )
    company_user = User.objects.create_user(
        username="notif_scope_company",
        email="notif_scope_company@example.com",
        role="company",
        password="pass",
    )
    company = CompanyProfile.objects.create(
        user=company_user,
        nif="923456789",
        legal_name="Empresa Scope",
        company_email=company_user.email,
        contact_name="Ana",
        contact_email="ana@example.com",
        status=CompanyProfile.STATUS_APPROVED,
    )
    internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        title="Estágio Scope",
        description="Desc",
        slots=1,
        location="Cidade Exemplo",
        status=Internship.STATUS_ACTIVE,
        start_date=timezone.now().date(),
        end_date=timezone.now().date() + timedelta(days=30),
    )
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    return director, assignment, operational_assignment


@pytest.mark.django_db
def test_unread_actionable_notifications_hide_items_after_director_loses_assignment_scope():
    director, assignment, operational_assignment = _director_assignment_notification_fixture()
    note = Notification.objects.create(
        recipient=director,
        type=NotificationType.PENDING_DAILY_LOG_REVIEW,
        title="Sumários pendentes de revisão",
        message="Existem sumários para rever.",
        link=director_assignment_url(assignment),
        metadata={"assignment_id": str(assignment.id), "notification_delivery": "actionable"},
    )
    operational_assignment.is_active = False
    operational_assignment.save(update_fields=["is_active", "updated_at"])

    client = APIClient()
    client.force_authenticate(user=director)

    unread_count = client.get("/api/notifications/unread-count/")
    unread_list = client.get("/api/notifications/", {"is_read": "false"})
    history = client.get("/api/notifications/")

    assert unread_count.status_code == status.HTTP_200_OK
    assert unread_count.data["unread_count"] == 0
    assert unread_list.status_code == status.HTTP_200_OK
    assert unread_list.data["count"] == 0
    assert history.status_code == status.HTTP_200_OK
    assert history.data["count"] == 1
    assert history.data["results"][0]["id"] == note.id
    assert history.data["results"][0]["link"] == ""
    assert history.data["results"][0]["target_url"] == ""
    assert history.data["results"][0]["metadata"]["notification_delivery"] == "historical"


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("notification_type", "expected_target"),
    [
        (NotificationType.PENDING_DAILY_LOG_REVIEW, director_pending_daily_logs_url),
        (NotificationType.PENDING_EXCEPTION, director_pending_exceptions_url),
    ],
)
def test_notification_api_redirects_legacy_director_assignment_links_to_daily_logs(
    notification_type,
    expected_target,
):
    director, assignment, _operational_assignment = _director_assignment_notification_fixture()
    note = Notification.objects.create(
        recipient=director,
        type=notification_type,
        title="Notificação operacional antiga",
        message="Existe um registo pendente.",
        link=director_assignment_url(assignment),
        metadata={"assignment_id": str(assignment.id), "notification_delivery": "actionable"},
    )

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.get("/api/notifications/")

    assert response.status_code == status.HTTP_200_OK
    payload = next(item for item in response.data["results"] if item["id"] == note.id)
    assert payload["link"] == expected_target(assignment)
    assert payload["target_url"] == expected_target(assignment)


@pytest.mark.django_db
def test_notification_list_supports_page_size_and_read_filters_newest_first_without_cross_user_leakage():
    user = User.objects.create_user(username="user_page", email="page@escola.example", role="student", password="pass")
    other = User.objects.create_user(username="user_page_other", email="page_other@escola.example", role="student", password="pass")
    old = Notification.objects.create(
        recipient=user,
        type="sample",
        title="Old unread",
        message="old",
        is_read=False,
        link="/student/daily-log",
    )
    new = Notification.objects.create(
        recipient=user,
        type="sample",
        title="New unread",
        message="new",
        is_read=False,
        link="/student/assignments",
    )
    Notification.objects.create(recipient=user, type="sample", title="Read", message="read", is_read=True)
    Notification.objects.create(recipient=user, type="sample", title="Deleted", message="deleted", is_read=False, deleted_at=timezone.now())
    Notification.objects.create(recipient=other, type="sample", title="Foreign", message="foreign", is_read=False)
    Notification.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=1))
    Notification.objects.filter(pk=new.pk).update(created_at=timezone.now())

    client = APIClient()
    client.force_authenticate(user=user)

    response = client.get("/api/notifications/", {"page_size": "5", "is_read": "false"})
    assert response.status_code == status.HTTP_200_OK
    assert response.data["count"] == 2
    assert [item["title"] for item in response.data["results"]] == ["New unread", "Old unread"]
    assert response.data["results"][0]["target_url"] == "/student/assignments"
    assert "updated_at" not in response.data["results"][0]
    assert all(item["title"] != "Foreign" for item in response.data["results"])
    assert all(item["title"] != "Deleted" for item in response.data["results"])

    page_size_only = client.get("/api/notifications/", {"page_size": "5"})
    assert page_size_only.status_code == status.HTTP_200_OK
    assert page_size_only.data["count"] == 3

    read = client.get("/api/notifications/", {"is_read": "true"})
    assert read.status_code == status.HTTP_200_OK
    assert read.data["count"] == 1
    assert read.data["results"][0]["title"] == "Read"


@pytest.mark.django_db
def test_notification_api_rejects_anonymous_access():
    user = User.objects.create_user(username="user_anon", email="anon@escola.example", role="student", password="pass")
    note = Notification.objects.create(recipient=user, type="sample", title="Private", message="private")
    client = APIClient()

    responses = [
        client.get("/api/notifications/"),
        client.get("/api/notifications/", {"is_read": "false"}),
        client.get("/api/notifications/unread-count/"),
        client.post(f"/api/notifications/{note.id}/mark-read/"),
        client.delete(f"/api/notifications/{note.id}/"),
        client.post("/api/notifications/mark-all-read/"),
        client.delete("/api/notifications/delete-read/"),
    ]

    assert all(response.status_code in {status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN} for response in responses)
    note.refresh_from_db()
    assert note.is_read is False


@pytest.mark.django_db
def test_notification_delete_soft_deletes_and_excludes_from_list_count_and_mark_read():
    user = User.objects.create_user(username="user_delete", email="delete@escola.example", role="student", password="pass")
    note = Notification.objects.create(recipient=user, type="sample", title="Delete", message="delete", is_read=False)

    client = APIClient()
    client.force_authenticate(user=user)

    delete_response = client.delete(f"/api/notifications/{note.id}/")
    assert delete_response.status_code == status.HTTP_204_NO_CONTENT
    note.refresh_from_db()
    assert note.deleted_at is not None

    list_response = client.get("/api/notifications/")
    assert list_response.status_code == status.HTTP_200_OK
    assert list_response.data["count"] == 0

    unread_response = client.get("/api/notifications/unread-count/")
    assert unread_response.data["unread_count"] == 0

    mark_read = client.post(f"/api/notifications/{note.id}/mark-read/")
    assert mark_read.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_delete_read_notifications_soft_deletes_only_current_users_read_notifications():
    user = User.objects.create_user(username="user_delete_read", email="delete_read@escola.example", role="student", password="pass")
    other = User.objects.create_user(username="user_delete_read_other", email="delete_read_other@escola.example", role="student", password="pass")
    read = Notification.objects.create(recipient=user, type="sample", title="Read", message="read", is_read=True)
    unread = Notification.objects.create(recipient=user, type="sample", title="Unread", message="unread", is_read=False)
    foreign = Notification.objects.create(recipient=other, type="sample", title="Foreign", message="foreign", is_read=True)

    client = APIClient()
    client.force_authenticate(user=user)

    response = client.delete("/api/notifications/delete-read/")
    assert response.status_code == status.HTTP_200_OK
    assert response.data["deleted"] == 1

    for note in [read, unread, foreign]:
        note.refresh_from_db()
    assert read.deleted_at is not None
    assert unread.deleted_at is None
    assert foreign.deleted_at is None

    list_response = client.get("/api/notifications/")
    assert list_response.data["count"] == 1
    assert list_response.data["results"][0]["title"] == "Unread"


@pytest.mark.django_db
def test_company_pending_operational_notification_targets_super_director_company_detail(monkeypatch):
    sent = []
    monkeypatch.setattr("users.utils.notifications.send_transactional_email", lambda **kwargs: sent.append(kwargs))
    super_director = User.objects.create_user(
        username="super_company_note",
        email="super_company_note@escola.example",
        role="super_director",
        password="pass",
    )
    company_user = User.objects.create_user(
        username="company_note",
        email="company_note@example.com",
        role="company",
        password="pass",
    )
    profile = CompanyProfile.objects.create(
        user=company_user,
        nif="923456789",
        legal_name="Empresa Notificada",
        company_email="company_note@example.com",
        contact_name="Ana",
        contact_email="ana@example.com",
        status=CompanyProfile.STATUS_PENDING,
    )

    assert dispatch_notification(COMPANY_REGISTERED_PENDING, profile) is True

    note = Notification.objects.get(recipient=super_director, type=COMPANY_REGISTERED_PENDING)
    assert note.link == f"/super-director/companies/{profile.uuid}"
    assert sent


@pytest.mark.django_db
def test_company_notification_uses_requested_course_scope_for_super_director_recipients(monkeypatch):
    monkeypatch.setattr("users.utils.notifications.send_transactional_email", lambda **kwargs: None)
    school_year = _school_year()
    course = Course.objects.create(name="Informática", code="INF")
    other_course = Course.objects.create(name="Turismo", code="TUR")
    scoped_super = User.objects.create_user(
        username="scoped_super",
        email="scoped_super@escola.example",
        role="super_director",
        password="pass",
    )
    unrelated_super = User.objects.create_user(
        username="unrelated_super",
        email="unrelated_super@escola.example",
        role="super_director",
        password="pass",
    )
    _link_super_director_to_courses(scoped_super, school_year, course)
    _link_super_director_to_courses(unrelated_super, school_year, other_course)
    profile = _company_profile("requested_scope", requested_course_ids=[course.id])

    assert dispatch_notification(COMPANY_REGISTERED_PENDING, profile) is True

    assert Notification.objects.filter(recipient=scoped_super, type=COMPANY_REGISTERED_PENDING).exists()
    assert not Notification.objects.filter(recipient=unrelated_super, type=COMPANY_REGISTERED_PENDING).exists()


@pytest.mark.django_db
def test_company_notification_uses_explicit_company_course_scope(monkeypatch):
    monkeypatch.setattr("users.utils.notifications.send_transactional_email", lambda **kwargs: None)
    school_year = _school_year()
    course = Course.objects.create(name="Gestão", code="GES")
    other_course = Course.objects.create(name="Mecânica", code="MEC")
    scoped_super = User.objects.create_user(
        username="explicit_scoped_super",
        email="explicit_scoped_super@escola.example",
        role="super_director",
        password="pass",
    )
    unrelated_super = User.objects.create_user(
        username="explicit_unrelated_super",
        email="explicit_unrelated_super@escola.example",
        role="super_director",
        password="pass",
    )
    _link_super_director_to_courses(scoped_super, school_year, course)
    _link_super_director_to_courses(unrelated_super, school_year, other_course)
    profile = _company_profile("explicit_scope")
    CompanyCourseScope.objects.create(company=profile, course=course, school_year=school_year, is_active=True)

    assert dispatch_notification(COMPANY_INVITE_SIGNUP_PENDING, profile) is True

    assert Notification.objects.filter(recipient=scoped_super, type=COMPANY_INVITE_SIGNUP_PENDING).exists()
    assert not Notification.objects.filter(recipient=unrelated_super, type=COMPANY_INVITE_SIGNUP_PENDING).exists()


@pytest.mark.django_db
def test_company_notification_deduplicates_duplicate_super_director_responsibilities(monkeypatch):
    monkeypatch.setattr("users.utils.notifications.send_transactional_email", lambda **kwargs: None)
    school_year = _school_year()
    course = Course.objects.create(name="Design", code="DSG")
    super_director = User.objects.create_user(
        username="duplicate_scope_super",
        email="duplicate_scope_super@escola.example",
        role="super_director",
        password="pass",
    )
    _link_super_director_to_courses(super_director, school_year, course)
    _link_super_director_to_courses(super_director, school_year, course)
    profile = _company_profile("duplicate_scope", requested_course_ids=[course.id])

    assert dispatch_notification(COMPANY_REGISTERED_PENDING, profile) is True

    assert Notification.objects.filter(recipient=super_director, type=COMPANY_REGISTERED_PENDING).count() == 1


@pytest.mark.django_db
def test_company_notification_falls_back_when_company_has_no_course_scope(monkeypatch):
    monkeypatch.setattr("users.utils.notifications.send_transactional_email", lambda **kwargs: None)
    super_director = User.objects.create_user(
        username="fallback_super",
        email="fallback_super@escola.example",
        role="super_director",
        password="pass",
    )
    profile = _company_profile("fallback")

    assert dispatch_notification(COMPANY_REGISTERED_PENDING, profile) is True

    assert Notification.objects.filter(recipient=super_director, type=COMPANY_REGISTERED_PENDING).exists()


@pytest.mark.django_db
def test_company_onboarding_notification_keeps_company_target_url(monkeypatch):
    monkeypatch.setattr("users.utils.notifications.send_transactional_email", lambda **kwargs: None)
    school_year = _school_year()
    course = Course.objects.create(name="Comércio", code="COM")
    super_director = User.objects.create_user(
        username="onboarding_scoped_super",
        email="onboarding_scoped_super@escola.example",
        role="super_director",
        password="pass",
    )
    _link_super_director_to_courses(super_director, school_year, course)
    profile = _company_profile("onboarding_scope", onboarding_submitted_at=timezone.now())
    CompanyCourseScope.objects.create(company=profile, course=course, school_year=school_year, is_active=True)

    assert dispatch_notification(COMPANY_ONBOARDING_SUBMITTED_TO_DC, profile) is True

    note = Notification.objects.get(recipient=super_director, type=COMPANY_ONBOARDING_SUBMITTED_TO_DC)
    assert note.link == f"/super-director/companies/{profile.uuid}"
