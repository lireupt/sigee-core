import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from users.models import (
    ClassGroup,
    Course,
    CurricularYear,
    DirectorCourse,
    DirectorProfile,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupCourseDirectorAssignment,
    OperationalGroupMembership,
    SchoolYear,
    SchoolResponsibility,
    User,
)
from users.utils.course_scopes import get_course_scope_entries_for_context


@pytest.fixture(autouse=True)
def escola_school_domain(monkeypatch):
    """Pin school-domain config to escola.example for this module."""
    monkeypatch.setenv("SIGEE_SCHOOL_EMAIL_DOMAIN", "escola.example")
    monkeypatch.setenv("SIGEE_STUDENT_EMAIL_TEMPLATE", "a{process_number}@escola.example")
    monkeypatch.setenv("SIGEE_STUDENT_EMAIL_REGEX", r"^a(?P<process_number>\d+)@escola.example$")
    monkeypatch.setenv("SIGEE_DIRECTOR_EMAIL_REGEX", r"^[a-z]+(?:\.[a-z]+)+@escola.example$")
    monkeypatch.setenv("SIGEE_TECHNICIAN_EMAIL_REGEX", r"^[a-z]+(?:-[a-z]+)+@escola.example$")
    monkeypatch.delenv("AUTH_ALLOWED_EMAIL_DOMAINS", raising=False)


def _link_super_director_to_director_and_course(super_director, director, course):
    school_year, _ = SchoolYear.objects.get_or_create(
        code="2025/2026",
        defaults={
            "starts_on": "2025-09-01",
            "ends_on": "2026-07-31",
            "status": SchoolYear.STATUS_ACTIVE,
        },
    )
    group = OperationalGroup.objects.create(name="Grupo diretores", is_active=True)
    OperationalGroupMembership.objects.create(
        group=group,
        user=super_director,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    OperationalGroupMembership.objects.create(
        group=group,
        user=director,
        role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
    )
    OperationalGroupCourse.objects.create(group=group, course=course)
    # Coordination areas are now permanent and have no school_year FK.
    # Tests still need the year that was active when the area was set up,
    # so expose it as a non-persistent helper attribute.
    group.school_year = school_year
    return group


@pytest.mark.django_db
def test_director_cannot_invite_student_outside_scope():
    director = User.objects.create_user(username="dir", email="dir@example.com", role="director", password="pass")
    director_profile = DirectorProfile.objects.create(user=director)
    course_a = Course.objects.create(name="TIS", code="TIS")
    course_b = Course.objects.create(name="ENG", code="ENG")
    DirectorCourse.objects.create(director=director_profile, course=course_a, is_active=True)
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
    out_of_scope_class_group = ClassGroup.objects.create(
        school_year=school_year,
        course=course_b,
        curricular_year=2,
        code="A1",
        label="2.º A1",
    )

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.post(
        "/api/invites/",
        {
            "email": "a12345@escola.example",
            "role": "student",
            "meta": {
                "course_id": str(course_b.id),
                "class_group_id": out_of_scope_class_group.id,
                "school_year": "2025/2026",
                "curricular_year": 2,
                "nif": "123456789",
            },
        },
        format="json",
    )
    assert resp.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_super_director_can_assign_courses_to_director():
    super_director = User.objects.create_user(
        username="sup", email="sup@example.com", role="super_director", password="pass"
    )
    director = User.objects.create_user(username="dir", email="dir@escola.example", role="director", password="pass")
    director_profile = DirectorProfile.objects.create(user=director)
    course = Course.objects.create(name="TIS", code="TIS")
    _link_super_director_to_director_and_course(super_director, director, course)

    client = APIClient()
    client.force_authenticate(user=super_director)
    resp = client.put(
        f"/api/directors/{director_profile.id}/courses/",
        {"courses": [{"course_id": course.id, "is_active": True}]},
        format="json",
    )
    assert resp.status_code == status.HTTP_200_OK
    assert DirectorCourse.objects.filter(director=director_profile, course=course, is_active=True).exists()


@pytest.mark.django_db
def test_super_director_can_assign_course_to_director_without_operational_membership():
    super_director = User.objects.create_user(
        username="sup_assign_no_membership",
        email="sup_assign_no_membership@example.com",
        role="super_director",
        password="pass",
    )
    director = User.objects.create_user(
        username="dir_assign_no_membership",
        email="dir.assignnomembership@escola.example",
        role="director",
        password="pass",
    )
    director_profile = DirectorProfile.objects.create(user=director)
    course = Course.objects.create(name="Informática", code="INF-NOMEM")
    school_year, _ = SchoolYear.objects.get_or_create(
        code="2025/2026",
        defaults={
            "starts_on": "2025-09-01",
            "ends_on": "2026-07-31",
            "status": SchoolYear.STATUS_ACTIVE,
        },
    )

    client = APIClient()
    client.force_authenticate(user=super_director)
    resp = client.put(
        f"/api/directors/{director_profile.id}/courses/?school_year={school_year.code}",
        {"courses": [{"course_id": course.id, "is_active": True}]},
        format="json",
    )

    assert resp.status_code == status.HTTP_200_OK
    assert DirectorCourse.objects.filter(director=director_profile, course=course, is_active=True).exists()


@pytest.mark.django_db
def test_director_course_update_rejects_mismatched_director_id_payload():
    super_director = User.objects.create_user(
        username="sup_mismatch", email="sup_mismatch@example.com", role="super_director", password="pass"
    )
    director_a = User.objects.create_user(username="dir_a_mismatch", email="dir_a_mismatch@escola.example", role="director", password="pass")
    director_b = User.objects.create_user(username="dir_b_mismatch", email="dir_b_mismatch@escola.example", role="director", password="pass")
    director_profile_a = DirectorProfile.objects.create(user=director_a)
    director_profile_b = DirectorProfile.objects.create(user=director_b)
    course = Course.objects.create(name="Informática", code="INF-MISMATCH")
    group = _link_super_director_to_director_and_course(super_director, director_a, course)
    OperationalGroupMembership.objects.create(
        group=group,
        user=director_b,
        role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
    )

    client = APIClient()
    client.force_authenticate(user=super_director)
    resp = client.put(
        f"/api/directors/{director_profile_a.id}/courses/?school_year={group.school_year.code}",
        {
            "director_id": director_profile_b.id,
            "courses": [{"course_id": course.id, "is_active": True}],
        },
        format="json",
    )

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert resp.data["director_id"] == "O Diretor da atribuição não pode ser alterado neste formulário."
    assert not DirectorCourse.objects.filter(director=director_profile_a, course=course).exists()
    assert not DirectorCourse.objects.filter(director=director_profile_b, course=course).exists()


@pytest.mark.django_db
def test_director_list_exposes_onboarding_interest_for_course_assignment_modal():
    super_director = User.objects.create_user(
        username="sup_onboarding_modal", email="sup_onboarding_modal@example.com", role="super_director", password="pass"
    )
    director = User.objects.create_user(
        username="dir_onboarding_modal",
        email="dir_onboarding_modal@escola.example",
        first_name="Hélder",
        last_name="Oliveira",
        role="director",
        password="pass",
    )
    course = Course.objects.create(name="Informática", code="INF-ONB")
    director_profile = DirectorProfile.objects.create(
        user=director,
        onboarding_preferred_course=course,
        onboarding_note="Tenho experiência nesta área.",
        onboarding_interest_submitted_at=timezone.now(),
    )
    group = _link_super_director_to_director_and_course(super_director, director, course)

    client = APIClient()
    client.force_authenticate(user=super_director)
    resp = client.get(f"/api/directors/?school_year={group.school_year.code}")

    assert resp.status_code == status.HTTP_200_OK
    item = next(item for item in resp.data["results"] if item["id"] == director_profile.id)
    assert item["onboarding_interest_submitted"] is True
    assert item["preferred_course"]["id"] == course.id
    assert item["onboarding_note"] == "Tenho experiência nesta área."
    assert item["onboarding_submitted_at"]


@pytest.mark.django_db
def test_director_list_includes_active_director_without_courses_membership_or_preferred_context():
    super_director = User.objects.create_user(
        username="sup_available_directors",
        email="sup_available_directors@example.com",
        role="super_director",
        password="pass",
    )
    director = User.objects.create_user(
        username="super.demo",
        email="super.demo@escola.example",
        first_name="Hélder",
        last_name="Almeida",
        role="director",
        password="pass",
    )
    director.preferred_staff_context = None
    director.save(update_fields=["preferred_staff_context"])
    director_profile = DirectorProfile.objects.create(user=director)
    school_year, _ = SchoolYear.objects.get_or_create(
        code="2025/2026",
        defaults={
            "starts_on": "2025-09-01",
            "ends_on": "2026-07-31",
            "status": SchoolYear.STATUS_ACTIVE,
        },
    )

    client = APIClient()
    client.force_authenticate(user=super_director)
    resp = client.get(f"/api/directors/?active=1&school_year={school_year.code}")

    assert resp.status_code == status.HTTP_200_OK
    item = next(item for item in resp.data["results"] if item["id"] == director_profile.id)
    assert item["email"] == "super.demo@escola.example"
    assert item["full_name"] == "Hélder Almeida"
    assert item["is_active"] is True
    assert item["user_is_active"] is True
    assert item["courses"] == []


@pytest.mark.django_db
def test_director_list_keeps_director_with_courses_visible():
    super_director = User.objects.create_user(
        username="sup_director_with_courses",
        email="sup_director_with_courses@example.com",
        role="super_director",
        password="pass",
    )
    director = User.objects.create_user(
        username="dir_with_courses",
        email="dir.withcourses@escola.example",
        role="director",
        password="pass",
    )
    director_profile = DirectorProfile.objects.create(user=director)
    course = Course.objects.create(name="Informática", code="INF-LIST")
    school_year, _ = SchoolYear.objects.get_or_create(
        code="2025/2026",
        defaults={
            "starts_on": "2025-09-01",
            "ends_on": "2026-07-31",
            "status": SchoolYear.STATUS_ACTIVE,
        },
    )
    DirectorCourse.objects.create(
        director=director_profile,
        course=course,
        school_year=school_year,
        is_active=True,
    )

    client = APIClient()
    client.force_authenticate(user=super_director)
    resp = client.get(f"/api/directors/?active=1&school_year={school_year.code}")

    assert resp.status_code == status.HTTP_200_OK
    item = next(item for item in resp.data["results"] if item["id"] == director_profile.id)
    assert [course_item["id"] for course_item in item["courses"]] == [course.id]


@pytest.mark.django_db
def test_super_director_can_remove_director_course_without_active_class_group_scope():
    super_director = User.objects.create_user(
        username="sup_remove_course", email="sup_remove_course@example.com", role="super_director", password="pass"
    )
    director = User.objects.create_user(username="dir_remove_course", email="dir_remove_course@escola.example", role="director", password="pass")
    director_profile = DirectorProfile.objects.create(user=director)
    course_a = Course.objects.create(name="Informática", code="INF-REM")
    course_b = Course.objects.create(name="Mecânica", code="MEC-REM")
    group = _link_super_director_to_director_and_course(super_director, director, course_a)
    OperationalGroupCourse.objects.create(group=group, course=course_b)
    school_year = group.school_year
    DirectorCourse.objects.create(director=director_profile, course=course_a, school_year=school_year, is_active=True)
    DirectorCourse.objects.create(director=director_profile, course=course_b, school_year=school_year, is_active=True)

    client = APIClient()
    client.force_authenticate(user=super_director)
    resp = client.put(
        f"/api/directors/{director_profile.id}/courses/?school_year={school_year.code}",
        {"courses": [{"course_id": course_b.id, "is_active": True}]},
        format="json",
    )

    assert resp.status_code == status.HTTP_200_OK
    assert not DirectorCourse.objects.filter(director=director_profile, course=course_a, school_year=school_year).exists()
    assert DirectorCourse.objects.filter(director=director_profile, course=course_b, school_year=school_year, is_active=True).exists()
    assert [item["id"] for item in resp.data] == [course_b.id]


@pytest.mark.django_db
def test_super_director_cannot_remove_director_course_with_active_class_group_scope():
    super_director = User.objects.create_user(
        username="sup_block_course", email="sup_block_course@example.com", role="super_director", password="pass"
    )
    director = User.objects.create_user(username="dir_block_course", email="dir_block_course@escola.example", role="director", password="pass")
    director_profile = DirectorProfile.objects.create(user=director)
    course = Course.objects.create(name="Informática", code="INF-BLOCK")
    group = _link_super_director_to_director_and_course(super_director, director, course)
    school_year = group.school_year
    group_course = OperationalGroupCourse.objects.get(group=group, course=course)
    year, _ = CurricularYear.objects.update_or_create(
        value=2,
        defaults={"label": "2.º ano", "ordering": 2, "is_active": True},
    )
    class_group = ClassGroup.objects.create(
        school_year=school_year,
        course=course,
        curricular_year=2,
        code="A",
        label="2.º A",
    )
    DirectorCourse.objects.create(director=director_profile, course=course, school_year=school_year, is_active=True)
    OperationalGroupCourseDirectorAssignment.objects.create(
        group_course=group_course,
        curricular_year=year,
        class_group=class_group,
        director=director,
    )

    client = APIClient()
    client.force_authenticate(user=super_director)
    resp = client.put(
        f"/api/directors/{director_profile.id}/courses/?school_year={school_year.code}",
        {"courses": []},
        format="json",
    )

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert str(course.id) in resp.data["course_ids"]
    assert "turmas ativas atribuídas" in resp.data["course_ids"][str(course.id)]
    assert DirectorCourse.objects.filter(director=director_profile, course=course, school_year=school_year, is_active=True).exists()


@pytest.mark.django_db
def test_super_director_deactivates_director_without_active_class_group_scope():
    super_director = User.objects.create_user(
        username="sup_deactivate", email="sup_deactivate@example.com", role="super_director", password="pass"
    )
    director = User.objects.create_user(username="dir_deactivate", email="dir_deactivate@escola.example", role="director", password="pass")
    director_profile = DirectorProfile.objects.create(user=director)
    course = Course.objects.create(name="Informática", code="INF-DEACT")
    group = _link_super_director_to_director_and_course(super_director, director, course)
    DirectorCourse.objects.create(director=director_profile, course=course, school_year=group.school_year, is_active=True)
    SchoolResponsibility.objects.create(
        user=director,
        responsibility=SchoolResponsibility.RESPONSIBILITY_DIRECTOR,
        is_active=True,
    )

    client = APIClient()
    client.force_authenticate(user=super_director)
    resp = client.post(
        f"/api/super-director/directors/{director_profile.id}/deactivate/",
        {
            "confirmation_email": "dir_deactivate@escola.example",
            "reason": "saída da escola",
            "note": "Contrato terminou.",
        },
        format="json",
    )

    assert resp.status_code == status.HTTP_200_OK
    director_profile.refresh_from_db()
    director.refresh_from_db()
    assert director_profile.is_active is False
    assert director_profile.deactivation_reason == "saída da escola"
    assert director.is_active is False
    assert not DirectorCourse.objects.filter(director=director_profile, is_active=True).exists()
    assert not SchoolResponsibility.objects.filter(
        user=director,
        responsibility=SchoolResponsibility.RESPONSIBILITY_DIRECTOR,
        is_active=True,
    ).exists()
    assert get_course_scope_entries_for_context(
        director,
        SchoolResponsibility.RESPONSIBILITY_DIRECTOR,
        school_year=group.school_year.code,
    ) == []


@pytest.mark.django_db
def test_super_director_deactivation_requires_matching_email():
    super_director = User.objects.create_user(
        username="sup_email_confirm", email="sup_email_confirm@example.com", role="super_director", password="pass"
    )
    director = User.objects.create_user(username="dir_email_confirm", email="dir_email_confirm@escola.example", role="director", password="pass")
    director_profile = DirectorProfile.objects.create(user=director)
    course = Course.objects.create(name="Informática", code="INF-CONF")
    _link_super_director_to_director_and_course(super_director, director, course)

    client = APIClient()
    client.force_authenticate(user=super_director)
    resp = client.post(
        f"/api/super-director/directors/{director_profile.id}/deactivate/",
        {"confirmation_email": "outro@escola.example"},
        format="json",
    )

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert resp.data["confirmation_email"] == "Escreva o email institucional do Diretor para confirmar."
    director_profile.refresh_from_db()
    assert director_profile.is_active is True


@pytest.mark.django_db
def test_super_director_cannot_deactivate_director_with_active_class_group_scope():
    super_director = User.objects.create_user(
        username="sup_deactivate_block", email="sup_deactivate_block@example.com", role="super_director", password="pass"
    )
    director = User.objects.create_user(username="dir_deactivate_block", email="dir_deactivate_block@escola.example", role="director", password="pass")
    director_profile = DirectorProfile.objects.create(user=director)
    course = Course.objects.create(name="Informática", code="INF-DEACT-BLOCK")
    group = _link_super_director_to_director_and_course(super_director, director, course)
    school_year = group.school_year
    group_course = OperationalGroupCourse.objects.get(group=group, course=course)
    year, _ = CurricularYear.objects.update_or_create(
        value=2,
        defaults={"label": "2.º ano", "ordering": 2, "is_active": True},
    )
    class_group = ClassGroup.objects.create(
        school_year=school_year,
        course=course,
        curricular_year=2,
        code="A",
        label="2.º A",
    )
    DirectorCourse.objects.create(director=director_profile, course=course, school_year=school_year, is_active=True)
    OperationalGroupCourseDirectorAssignment.objects.create(
        group_course=group_course,
        curricular_year=year,
        class_group=class_group,
        director=director,
    )

    client = APIClient()
    client.force_authenticate(user=super_director)
    resp = client.post(
        f"/api/super-director/directors/{director_profile.id}/deactivate/",
        {"confirmation_email": director.email},
        format="json",
    )

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "turmas ativas atribuídas" in resp.data["detail"]
    director_profile.refresh_from_db()
    assert director_profile.is_active is True
    assert DirectorCourse.objects.filter(director=director_profile, course=course, school_year=school_year, is_active=True).exists()


@pytest.mark.django_db
def test_deactivated_director_is_not_available_for_class_group_assignment():
    super_director = User.objects.create_user(
        username="sup_option_inactive", email="sup_option_inactive@example.com", role="super_director", password="pass"
    )
    director = User.objects.create_user(username="dir_option_inactive", email="dir_option_inactive@escola.example", role="director", password="pass")
    director_profile = DirectorProfile.objects.create(user=director, is_active=False)
    course = Course.objects.create(name="Informática", code="INF-INACTIVE-OPT")
    group = _link_super_director_to_director_and_course(super_director, director, course)
    DirectorCourse.objects.create(director=director_profile, course=course, school_year=group.school_year, is_active=True)
    director.is_active = False
    director.save(update_fields=["is_active"])

    client = APIClient()
    client.force_authenticate(user=super_director)
    resp = client.get(
        f"/api/super-director/groups/director-options/?course_id={course.id}&school_year={group.school_year.code}"
    )

    assert resp.status_code == status.HTTP_200_OK
    assert director.id not in {item["id"] for item in resp.data}


@pytest.mark.django_db
def test_reactivate_director_does_not_restore_course_associations():
    super_director = User.objects.create_user(
        username="sup_reactivate", email="sup_reactivate@example.com", role="super_director", password="pass"
    )
    director = User.objects.create_user(username="dir_reactivate", email="dir_reactivate@escola.example", role="director", password="pass", is_active=False)
    director_profile = DirectorProfile.objects.create(user=director, is_active=False)
    course = Course.objects.create(name="Informática", code="INF-REACT")
    group = _link_super_director_to_director_and_course(super_director, director, course)
    DirectorCourse.objects.create(director=director_profile, course=course, school_year=group.school_year, is_active=False)

    client = APIClient()
    client.force_authenticate(user=super_director)
    resp = client.post(f"/api/super-director/directors/{director_profile.id}/reactivate/", {}, format="json")

    assert resp.status_code == status.HTTP_200_OK
    director_profile.refresh_from_db()
    director.refresh_from_db()
    assert director_profile.is_active is True
    assert director.is_active is True
    assert not DirectorCourse.objects.filter(director=director_profile, course=course, school_year=group.school_year, is_active=True).exists()


@pytest.mark.django_db
def test_super_director_director_course_management_is_year_scoped():
    super_director = User.objects.create_user(
        username="sup_year_scope", email="sup_year_scope@example.com", role="super_director", password="pass"
    )
    director = User.objects.create_user(username="dir_year", email="dir_year@escola.example", role="director", password="pass")
    director_profile = DirectorProfile.objects.create(user=director)
    course = Course.objects.create(name="TIS Year", code="TISY")
    school_year_a = SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-07-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    school_year_b = SchoolYear.objects.create(
        code="2026/2027",
        starts_on="2026-09-01",
        ends_on="2027-07-31",
        status=SchoolYear.STATUS_PLANNED,
    )
    group = OperationalGroup.objects.create(name="Grupo ano A", is_active=True)
    OperationalGroupMembership.objects.create(
        group=group,
        user=super_director,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    OperationalGroupMembership.objects.create(
        group=group,
        user=director,
        role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
    )
    OperationalGroupCourse.objects.create(group=group, course=course)

    client = APIClient()
    client.force_authenticate(user=super_director)

    put_resp = client.put(
        f"/api/directors/{director_profile.id}/courses/?school_year={school_year_a.code}",
        {"courses": [{"course_id": course.id, "is_active": True}]},
        format="json",
    )
    assert put_resp.status_code == status.HTTP_200_OK
    assert DirectorCourse.objects.filter(
        director=director_profile,
        course=course,
        school_year=school_year_a,
        is_active=True,
    ).exists()
    assert not DirectorCourse.objects.filter(
        director=director_profile,
        course=course,
        school_year=school_year_b,
    ).exists()

    # Coordination areas are permanent: the super-director keeps access to
    # their director's record regardless of the school_year query. Annual
    # narrowing is enforced downstream on DirectorCourse rows themselves.
    get_resp = client.get(f"/api/directors/{director_profile.id}/courses/?school_year={school_year_b.code}")
    assert get_resp.status_code == status.HTTP_200_OK
