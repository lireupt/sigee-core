import pytest
from datetime import timedelta
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient
from django.test import override_settings

from users.models import (
    User,
    CompanyProfile,
    Invitation,
    Course,
    CompanyCourse,
    CompanyCourseScope,
    InvitationCourse,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolResponsibility,
    SchoolYear,
)


def _link_super_director_to_course(super_director, course, school_year=None):
    school_year = school_year or SchoolYear.objects.filter(status=SchoolYear.STATUS_ACTIVE).first()
    if school_year is None:
        school_year = SchoolYear.objects.create(
            code=f"{course.code}{super_director.id or 'x'}",
            starts_on="2025-09-01",
            ends_on="2026-07-31",
            status=SchoolYear.STATUS_PLANNED,
        )
    group = OperationalGroup.objects.create(name=f"Grupo {course.code}", is_active=True)
    OperationalGroupMembership.objects.create(
        group=group,
        user=super_director,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    OperationalGroupCourse.objects.create(group=group, course=course)
    return group


def _link_director_to_course(director, course, school_year):
    from tests.helpers.director_scope import assign_director_to_course

    return assign_director_to_course(
        director,
        course,
        school_year=school_year,
        curricular_year=2,
        class_group_code=f"2A-{course.code}",
        group_name=f"Grupo Diretor {course.code}",
    )


def _grant_responsibility(user, code):
    return SchoolResponsibility.objects.create(user=user, responsibility=code, is_active=True)


def _mk_active_school_year(code="2025/2026"):
    return SchoolYear.objects.create(
        code=code,
        starts_on="2025-09-01",
        ends_on="2026-07-31",
        status=SchoolYear.STATUS_ACTIVE,
    )


@pytest.mark.django_db
@override_settings(LEGACY_INVITES_ENABLED=True, FRONTEND_BASE_URL="http://localhost:5173")
def test_company_invite_happy_path():
    admin = User.objects.create_superuser(username="admin", email="admin@example.com", password="pass")
    active_year = _mk_active_school_year()
    course = Course.objects.create(name="TIS", code="TIS")
    client = APIClient()
    client.force_authenticate(user=admin)

    resp = client.post(
        "/api/invitations/company/",
        {"email": "company@example.com", "courses": [course.id]},
        format="json",
    )
    assert resp.status_code == status.HTTP_201_CREATED
    invitation = Invitation.objects.get(email="company@example.com")
    assert invitation.target_role == "company"


@pytest.mark.django_db
@override_settings(LEGACY_INVITES_ENABLED=True, FRONTEND_BASE_URL="http://localhost:5173")
def test_super_director_can_create_company_invite_without_staff_flag():
    super_director = User.objects.create_user(
        username="supdir",
        email="supdir@example.com",
        password="pass",
        role="super_director",
    )
    active_year = _mk_active_school_year()
    course = Course.objects.create(name="TIS", code="TIS")
    _link_super_director_to_course(super_director, course, active_year)
    client = APIClient()
    client.force_authenticate(user=super_director)

    resp = client.post(
        "/api/invitations/company/",
        {"email": "new-company@example.com", "courses": [course.id]},
        format="json",
    )

    assert resp.status_code == status.HTTP_201_CREATED
    invitation = Invitation.objects.get(email="new-company@example.com")
    assert invitation.role == "company"
    assert invitation.created_by_id == super_director.id
    assert invitation.target_role == "company"


@pytest.mark.django_db
@override_settings(LEGACY_INVITES_ENABLED=True, FRONTEND_BASE_URL="http://localhost:5173")
def test_super_director_can_create_company_invite_without_courses():
    super_director = User.objects.create_user(
        username="supdir_no_courses",
        email="supdir_no_courses@example.com",
        password="pass",
        role="super_director",
    )
    active_year = _mk_active_school_year()
    client = APIClient()
    client.force_authenticate(user=super_director)

    resp = client.post(
        "/api/invitations/company/",
        {"email": "no-courses-company@example.com", "courses": []},
        format="json",
    )

    assert resp.status_code == status.HTTP_201_CREATED
    invitation = Invitation.objects.get(email="no-courses-company@example.com")
    assert invitation.role == "company"
    assert invitation.target_role == "company"
    assert not InvitationCourse.objects.filter(invitation=invitation).exists()


@pytest.mark.django_db
@override_settings(LEGACY_INVITES_ENABLED=True, FRONTEND_BASE_URL="http://localhost:5173")
def test_company_invite_with_courses_still_links_courses():
    super_director = User.objects.create_user(
        username="supdir_with_courses",
        email="supdir_with_courses@example.com",
        password="pass",
        role="super_director",
    )
    active_year = _mk_active_school_year()
    course = Course.objects.create(name="TIS", code="TIS")
    _link_super_director_to_course(super_director, course, active_year)
    client = APIClient()
    client.force_authenticate(user=super_director)

    resp = client.post(
        "/api/invitations/company/",
        {"email": "with-courses-company@example.com", "courses": [course.id]},
        format="json",
    )

    assert resp.status_code == status.HTTP_201_CREATED
    invitation = Invitation.objects.get(email="with-courses-company@example.com")
    assert invitation.target_role == "company"
    assert InvitationCourse.objects.filter(invitation=invitation, course=course).exists()


@pytest.mark.django_db
@override_settings(LEGACY_INVITES_ENABLED=True, FRONTEND_BASE_URL="http://localhost:5173")
def test_company_invite_existing_company_email_conflict():
    admin = User.objects.create_superuser(username="admin2", email="admin2@example.com", password="pass")
    active_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-07-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="TIS", code="TIS")
    course2 = Course.objects.create(name="ENG", code="ENG")
    company = User.objects.create_user(username="comp", email="company@example.com", role="company", password="pass")
    profile = CompanyProfile.objects.create(
        user=company,
        nif="123456789",
        legal_name="ACME",
        company_email="company@example.com",
        contact_name="Contact",
        contact_email="contact@example.com",
        status=CompanyProfile.STATUS_APPROVED,
    )
    CompanyCourse.objects.create(company=profile, course=course, is_active=True)

    client = APIClient()
    client.force_authenticate(user=admin)
    resp = client.post(
        "/api/invitations/company/",
        {"email": "company@example.com", "courses": [course2.id]},
        format="json",
    )
    assert resp.status_code == status.HTTP_200_OK
    assert resp.data.get("code") == "company_preferences_updated"
    profile.refresh_from_db()
    assert profile.requested_course_ids == [course2.id]
    assert not CompanyCourse.objects.filter(company=profile, course=course2, is_active=True).exists()
    assert not CompanyCourseScope.objects.filter(
        company=profile,
        course=course2,
        school_year=active_year,
        is_active=True,
    ).exists()


@pytest.mark.django_db
@override_settings(LEGACY_INVITES_ENABLED=True, FRONTEND_BASE_URL="http://localhost:5173")
def test_existing_company_without_courses_returns_success_without_linking():
    admin = User.objects.create_superuser(username="admin_no_course_update", email="admin_ncu@example.com", password="pass")
    _mk_active_school_year()
    course = Course.objects.create(name="TIS", code="TIS")
    company = User.objects.create_user(username="comp_no_courses", email="company-nolink@example.com", role="company", password="pass")
    profile = CompanyProfile.objects.create(
        user=company,
        nif="223456789",
        legal_name="ACME No Link",
        company_email="company-nolink@example.com",
        contact_name="Contact",
        contact_email="contact-nolink@example.com",
        status=CompanyProfile.STATUS_APPROVED,
    )
    CompanyCourse.objects.create(company=profile, course=course, is_active=True)

    client = APIClient()
    client.force_authenticate(user=admin)
    resp = client.post(
        "/api/invitations/company/",
        {"email": "company-nolink@example.com", "courses": []},
        format="json",
    )

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data.get("code") == "company_already_exists"
    assert CompanyCourse.objects.filter(company=profile, course=course, is_active=True).count() == 1


@pytest.mark.django_db
@override_settings(LEGACY_INVITES_ENABLED=True, FRONTEND_BASE_URL="http://localhost:5173")
def test_company_invite_existing_active_invite_conflict():
    admin = User.objects.create_superuser(username="admin3", email="admin3@example.com", password="pass")
    _mk_active_school_year()
    course = Course.objects.create(name="TIS", code="TIS")
    Invitation.objects.create(email="company@example.com", role="company", expires_at=timezone.now() + timedelta(days=1))

    client = APIClient()
    client.force_authenticate(user=admin)
    resp = client.post(
        "/api/invitations/company/",
        {"email": "company@example.com", "courses": [course.id]},
        format="json",
    )
    assert resp.status_code == status.HTTP_409_CONFLICT
    assert resp.data.get("code") == "email_already_invited"


@pytest.mark.django_db
@override_settings(LEGACY_INVITES_ENABLED=True, FRONTEND_BASE_URL="http://localhost:5173")
def test_director_can_invite_company_within_own_scope():
    director = User.objects.create_user(username="dir", email="dir@example.com", role="director", password="pass")
    active_year = _mk_active_school_year()
    course = Course.objects.create(name="TIS", code="TIS")
    _link_director_to_course(director, course, active_year)
    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.post("/api/invitations/company/", {"email": "company@example.com"}, format="json")
    assert resp.status_code == status.HTTP_201_CREATED


@pytest.mark.django_db
@override_settings(LEGACY_INVITES_ENABLED=True, FRONTEND_BASE_URL="http://localhost:5173")
def test_dual_role_company_invite_respects_acting_context_without_scope_union():
    user = User.objects.create_user(
        username="dual_company_inviter",
        email="dual_company_inviter@example.com",
        role="super_director",
        password="pass",
    )
    active_year = _mk_active_school_year()
    director_course = Course.objects.create(name="Turismo", code="TUR")
    super_course = Course.objects.create(name="GPSI", code="GPSI")
    _link_director_to_course(user, director_course, active_year)
    _link_super_director_to_course(user, super_course, active_year)
    _grant_responsibility(user, SchoolResponsibility.RESPONSIBILITY_DIRECTOR)
    _grant_responsibility(user, SchoolResponsibility.RESPONSIBILITY_SUPER_DIRECTOR)

    client = APIClient()
    client.force_authenticate(user=user)

    director_ok = client.post(
        "/api/invitations/company/",
        {"email": "director-scope@example.com", "courses": [director_course.id]},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )
    assert director_ok.status_code == status.HTTP_201_CREATED

    director_forbidden = client.post(
        "/api/invitations/company/",
        {"email": "super-scope-forbidden@example.com", "courses": [super_course.id]},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )
    assert director_forbidden.status_code == status.HTTP_403_FORBIDDEN

    super_ok = client.post(
        "/api/invitations/company/",
        {"email": "super-scope@example.com", "courses": [super_course.id]},
        format="json",
        HTTP_X_ACTING_CONTEXT="super_director",
    )
    assert super_ok.status_code == status.HTTP_201_CREATED
    invitation = Invitation.objects.get(email="super-scope@example.com")
    assert invitation.created_by_id == user.id
    assert invitation.target_role == "company"
    assert set(InvitationCourse.objects.filter(invitation=invitation).values_list("course_id", flat=True)) == {super_course.id}


@pytest.mark.django_db
@override_settings(LEGACY_INVITES_ENABLED=True, FRONTEND_BASE_URL="http://localhost:5173")
def test_director_cannot_invite_company_outside_own_scope():
    director = User.objects.create_user(username="dir_scope", email="dir_scope@example.com", role="director", password="pass")
    active_year = _mk_active_school_year()
    course_allowed = Course.objects.create(name="TIS", code="TIS")
    course_denied = Course.objects.create(name="ENG", code="ENG")
    _link_director_to_course(director, course_allowed, active_year)
    client = APIClient()
    client.force_authenticate(user=director)

    resp = client.post(
        "/api/invitations/company/",
        {"email": "company-outside@example.com", "courses": [course_denied.id]},
        format="json",
    )

    assert resp.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
@override_settings(LEGACY_INVITES_ENABLED=True, FRONTEND_BASE_URL="http://localhost:5173")
def test_director_existing_company_updates_only_allowed_courses():
    director = User.objects.create_user(username="dir_existing", email="dir_existing@example.com", role="director", password="pass")
    active_year = _mk_active_school_year()
    course_allowed = Course.objects.create(name="TIS", code="TIS")
    course_other = Course.objects.create(name="ENG", code="ENG")
    _link_director_to_course(director, course_allowed, active_year)
    company = User.objects.create_user(username="existing_company", email="existing@example.com", role="company", password="pass")
    profile = CompanyProfile.objects.create(
        user=company,
        nif="323456789",
        legal_name="Existing",
        company_email="existing@example.com",
        contact_name="Contact",
        contact_email="existing-contact@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    CompanyCourse.objects.create(company=profile, course=course_other, is_active=True)

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.post(
        "/api/invitations/company/",
        {"email": "existing@example.com"},
        format="json",
    )

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data.get("code") == "company_preferences_updated"
    profile.refresh_from_db()
    assert profile.requested_course_ids == [course_allowed.id]
    assert not CompanyCourseScope.objects.filter(
        company=profile,
        course=course_allowed,
        school_year=active_year,
        is_active=True,
    ).exists()
    assert CompanyCourse.objects.get(company=profile, course=course_other).is_active is True


@pytest.mark.django_db
@override_settings(LEGACY_INVITES_ENABLED=False, LEGACY_COMPANY_INVITES_ENABLED=False)
def test_company_invite_blocked_for_admin_when_disabled():
    admin = User.objects.create_superuser(username="admin4", email="admin4@example.com", password="pass")
    client = APIClient()
    client.force_authenticate(user=admin)
    resp = client.post("/api/invitations/company/", {"email": "company@example.com"}, format="json")
    assert resp.status_code == status.HTTP_410_GONE


@pytest.mark.django_db
@override_settings(LEGACY_INVITES_ENABLED=False, LEGACY_COMPANY_INVITES_ENABLED=False)
def test_company_invite_blocked_for_super_director_when_disabled():
    super_director = User.objects.create_user(
        username="supdir_disabled",
        email="supdir_disabled@example.com",
        password="pass",
        role="super_director",
    )
    client = APIClient()
    client.force_authenticate(user=super_director)
    resp = client.post("/api/invitations/company/", {"email": "company@example.com"}, format="json")
    assert resp.status_code == status.HTTP_410_GONE


@pytest.mark.django_db
@override_settings(LEGACY_INVITES_ENABLED=False, LEGACY_COMPANY_INVITES_ENABLED=True, FRONTEND_BASE_URL="http://localhost:5173")
def test_company_invite_remains_available_when_generic_legacy_invites_are_disabled():
    admin = User.objects.create_superuser(username="admin_company_enabled", email="admin_company_enabled@example.com", password="pass")
    _mk_active_school_year()
    client = APIClient()
    client.force_authenticate(user=admin)
    resp = client.post("/api/invitations/company/", {"email": "company-enabled@example.com"}, format="json")
    assert resp.status_code == status.HTTP_201_CREATED


@pytest.mark.django_db
@override_settings(LEGACY_INVITES_ENABLED=True, FRONTEND_BASE_URL="http://localhost:5173")
def test_super_director_can_resend_company_invite():
    super_director = User.objects.create_user(
        username="supdir_resend",
        email="supdir_resend@example.com",
        password="pass",
        role="super_director",
    )
    _mk_active_school_year()
    invitation = Invitation.objects.create(
        email="company-resend@example.com",
        role="company",
        target_role="company",
        created_by=super_director,
        expires_at=timezone.now() + timedelta(days=1),
    )
    client = APIClient()
    client.force_authenticate(user=super_director)

    resp = client.post(f"/api/invitations/{invitation.id}/resend/", format="json")

    assert resp.status_code == status.HTTP_201_CREATED
    invitation.refresh_from_db()
    assert invitation.revoked_at is not None
    assert Invitation.objects.filter(email="company-resend@example.com", accepted=False).count() == 2


@pytest.mark.django_db
@override_settings(LEGACY_INVITES_ENABLED=True)
def test_company_invite_requires_active_school_year():
    admin = User.objects.create_superuser(username="admin_no_year", email="admin_no_year@example.com", password="pass")
    client = APIClient()
    client.force_authenticate(user=admin)

    resp = client.post(
        "/api/invitations/company/",
        {"email": "company-no-year@example.com"},
        format="json",
    )

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert resp.data.get("code") == "active_school_year_required"
    assert resp.data.get("detail") == "Não existe um ano letivo ativo. Ative primeiro um ano letivo."


@pytest.mark.django_db
@override_settings(LEGACY_INVITES_ENABLED=True)
def test_legacy_company_invitation_list_supports_pending_filter():
    super_director = User.objects.create_user(
        username="supdir_list",
        email="supdir_list@example.com",
        password="pass",
        role="super_director",
    )
    pending = Invitation.objects.create(
        email="pending-company@example.com",
        role="company",
        target_role="company",
        created_by=super_director,
        expires_at=timezone.now() + timedelta(days=1),
    )
    Invitation.objects.create(
        email="accepted-company@example.com",
        role="company",
        target_role="company",
        created_by=super_director,
        accepted=True,
        expires_at=timezone.now() + timedelta(days=1),
    )
    Invitation.objects.create(
        email="expired-company@example.com",
        role="company",
        target_role="company",
        created_by=super_director,
        expires_at=timezone.now() - timedelta(days=1),
    )
    client = APIClient()
    client.force_authenticate(user=super_director)

    resp = client.get("/api/invitations/", {"target_role": "company", "status": "pending"})

    assert resp.status_code == status.HTTP_200_OK
    results = resp.data.get("results", [])
    assert len(results) == 1
    assert results[0]["id"] == pending.id
    assert results[0]["status"] == "pending"
