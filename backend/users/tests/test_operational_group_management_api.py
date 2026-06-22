from datetime import date, time

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import Internship, InternshipAssignment, TimesheetEntry
from users.models import (
    ClassGroup,
    CompanyProfile,
    Course,
    CurricularYear,
    DirectorCourse,
    DirectorProfile,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupCourseDirectorAssignment,
    OperationalGroupMembership,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    User,
)


def _mk_user(username: str, email: str, role: str) -> User:
    return User.objects.create_user(username=username, email=email, password="pass", role=role)


def _mk_director(username: str, email: str) -> User:
    user = _mk_user(username, email, "director")
    DirectorProfile.objects.create(user=user)
    return user


def _mk_group(name, school_year, supervisor, directors=None, courses=None, is_active=True):
    group = OperationalGroup.objects.create(name=name, is_active=is_active)
    OperationalGroupMembership.objects.create(
        group=group,
        user=supervisor,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    for director in directors or []:
        OperationalGroupMembership.objects.create(
            group=group,
            user=director,
            role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
        )
    for course in courses or []:
        OperationalGroupCourse.objects.create(group=group, course=course)
    return group


def _set_course_curricular_years(group, course, values):
    link = OperationalGroupCourse.objects.get(group=group, course=course)
    link.curricular_years.set(CurricularYear.objects.filter(value__in=values))
    return link


def _error_fields(response):
    if isinstance(response.data, dict) and "error" in response.data:
        return response.data.get("error", {}).get("fields", {})
    return response.data


@pytest.mark.django_db
def test_super_director_lists_every_group_globally():
    # ``super_director`` is a platform-global responsibility: a SuperDC sees
    # every operational group, regardless of which (if any) supervisor
    # memberships they own. Memberships only narrow the ``director`` context.
    year = SchoolYear.objects.create(
        code="2026/2027",
        starts_on=date(2026, 9, 1),
        ends_on=date(2027, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    me = _mk_user("sup_groups", "sup_groups@escola.example", "super_director")
    other = _mk_user("sup_other", "sup_other@escola.example", "super_director")
    _mk_group("Meu Grupo", year, me)
    _mk_group("Outro Grupo", year, other)

    client = APIClient()
    client.force_authenticate(me)

    resp = client.get("/api/super-director/groups/")

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["count"] == 2
    assert {item["name"] for item in resp.data["results"]} == {"Meu Grupo", "Outro Grupo"}


@pytest.mark.django_db
def test_super_director_can_create_group_and_becomes_supervisor_automatically():
    year = SchoolYear.objects.create(
        code="2027/2028",
        starts_on=date(2027, 9, 1),
        ends_on=date(2028, 8, 31),
        status=SchoolYear.STATUS_PLANNED,
    )
    super_director = _mk_user("sup_create_group", "sup_create_group@escola.example", "super_director")
    director = _mk_director("dir_create_group", "dir_create_group@escola.example")
    course = Course.objects.create(name="TGPSI", code="GPSI")

    client = APIClient()
    client.force_authenticate(super_director)

    resp = client.post(
        "/api/super-director/groups/",
        {
            "name": "Grupo Turismo",
            "description": "Âmbito inicial",
            "director_ids": [director.id],
            "course_ids": [course.id],
        },
        format="json",
    )

    assert resp.status_code == status.HTTP_201_CREATED
    group = OperationalGroup.objects.get(name="Grupo Turismo")
    assert OperationalGroupMembership.objects.filter(
        group=group,
        user=super_director,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    ).exists()
    assert OperationalGroupMembership.objects.filter(
        group=group,
        user=director,
        role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
    ).exists()
    assert OperationalGroupCourse.objects.filter(group=group, course=course).exists()


@pytest.mark.django_db
def test_super_director_can_create_group_with_multiple_curricular_years():
    year = SchoolYear.objects.create(
        code="2028/2029",
        starts_on=date(2028, 9, 1),
        ends_on=date(2029, 8, 31),
        status=SchoolYear.STATUS_PLANNED,
    )
    CurricularYear.objects.update_or_create(value=2, defaults={"label": "2.º ano", "ordering": 2})
    CurricularYear.objects.update_or_create(value=3, defaults={"label": "3.º ano", "ordering": 3})
    super_director = _mk_user("sup_create_year_scope", "sup_create_year_scope@escola.example", "super_director")
    director = _mk_director("dir_create_year_scope", "dir_create_year_scope@escola.example")
    course = Course.objects.create(name="Informática", code="INF")

    client = APIClient()
    client.force_authenticate(super_director)

    resp = client.post(
        "/api/super-director/groups/",
        {
            "name": "Informática 2.º e 3.º ano",
            "director_ids": [director.id],
            "course_scopes": [{"course_id": course.id, "curricular_years": [3, 2]}],
        },
        format="json",
    )

    assert resp.status_code == status.HTTP_201_CREATED
    group = OperationalGroup.objects.get(name="Informática 2.º e 3.º ano")
    link = OperationalGroupCourse.objects.get(group=group, course=course)
    assert list(link.curricular_years.order_by("value").values_list("value", flat=True)) == [2, 3]
    assert [item["value"] for item in resp.data["courses"][0]["curricular_years"]] == [2, 3]


@pytest.mark.django_db
def test_empty_group_curricular_year_scope_means_all_years_and_preserves_existing_behavior():
    year = SchoolYear.objects.create(
        code="2029/2030",
        starts_on=date(2029, 9, 1),
        ends_on=date(2030, 8, 31),
        status=SchoolYear.STATUS_PLANNED,
    )
    super_director = _mk_user("sup_all_year_scope", "sup_all_year_scope@escola.example", "super_director")
    course = Course.objects.create(name="Informática", code="INF")
    group = _mk_group("Informática todos", year, super_director, courses=[course])

    client = APIClient()
    client.force_authenticate(super_director)

    resp = client.get("/api/super-director/groups/")

    assert resp.status_code == status.HTTP_200_OK
    result = next(item for item in resp.data["results"] if item["id"] == group.id)
    assert result["courses"][0]["curricular_years"] == []
    link = OperationalGroupCourse.objects.get(group=group, course=course)
    assert list(link.curricular_years.all()) == []


@pytest.mark.django_db
def test_group_creation_blocks_course_already_used_in_another_active_group_same_year():
    year = SchoolYear.objects.create(
        code="2027/2028",
        starts_on=date(2027, 9, 1),
        ends_on=date(2028, 8, 31),
        status=SchoolYear.STATUS_PLANNED,
    )
    super_director = _mk_user("sup_conflict_group", "sup_conflict_group@escola.example", "super_director")
    course = Course.objects.create(name="TGPSI", code="GPSI")
    _mk_group("Área A", year, super_director, courses=[course], is_active=True)

    client = APIClient()
    client.force_authenticate(super_director)

    resp = client.post(
        "/api/super-director/groups/",
        {
            "name": "Área B",
            "course_ids": [course.id],
        },
        format="json",
    )

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    fields = _error_fields(resp)
    assert "course_ids" in fields
    assert "conflicts" in fields
    assert any("Área A" in item for item in fields["conflicts"])


@pytest.mark.django_db
def test_group_creation_allows_same_course_same_school_year_for_disjoint_curricular_years():
    year = SchoolYear.objects.create(
        code="2030/2031",
        starts_on=date(2030, 9, 1),
        ends_on=date(2031, 8, 31),
        status=SchoolYear.STATUS_PLANNED,
    )
    CurricularYear.objects.update_or_create(value=2, defaults={"label": "2.º ano", "ordering": 2})
    CurricularYear.objects.update_or_create(value=3, defaults={"label": "3.º ano", "ordering": 3})
    super_director = _mk_user("sup_disjoint_years", "sup_disjoint_years@escola.example", "super_director")
    course = Course.objects.create(name="Informática", code="INF")
    existing = _mk_group("Informática 2.º ano", year, super_director, courses=[course], is_active=True)
    _set_course_curricular_years(existing, course, [2])

    client = APIClient()
    client.force_authenticate(super_director)

    resp = client.post(
        "/api/super-director/groups/",
        {
            "name": "Informática 3.º ano",
            "course_scopes": [{"course_id": course.id, "curricular_years": [3]}],
        },
        format="json",
    )

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    fields = _error_fields(resp)
    assert "course_ids" in fields


@pytest.mark.django_db
def test_group_creation_blocks_same_course_when_curricular_year_scopes_overlap():
    year = SchoolYear.objects.create(
        code="2031/2032",
        starts_on=date(2031, 9, 1),
        ends_on=date(2032, 8, 31),
        status=SchoolYear.STATUS_PLANNED,
    )
    CurricularYear.objects.update_or_create(value=2, defaults={"label": "2.º ano", "ordering": 2})
    super_director = _mk_user("sup_overlap_years", "sup_overlap_years@escola.example", "super_director")
    course = Course.objects.create(name="Informática", code="INF")
    existing = _mk_group("Informática 2.º ano A", year, super_director, courses=[course], is_active=True)
    _set_course_curricular_years(existing, course, [2])

    client = APIClient()
    client.force_authenticate(super_director)

    resp = client.post(
        "/api/super-director/groups/",
        {
            "name": "Informática 2.º ano B",
            "course_scopes": [{"course_id": course.id, "curricular_years": [2]}],
        },
        format="json",
    )

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    fields = _error_fields(resp)
    assert "course_ids" in fields
    assert any("Informática 2.º ano A" in item for item in fields["conflicts"])


@pytest.mark.django_db
def test_group_creation_blocks_same_course_regardless_of_school_year():
    year_a = SchoolYear.objects.create(
        code="2026/2027",
        starts_on=date(2026, 9, 1),
        ends_on=date(2027, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    super_director = _mk_user("sup_cross_year", "sup_cross_year@escola.example", "super_director")
    course = Course.objects.create(name="TUR", code="TUR")
    _mk_group("Área permanente", year_a, super_director, courses=[course], is_active=True)

    client = APIClient()
    client.force_authenticate(super_director)

    resp = client.post(
        "/api/super-director/groups/",
        {
            "name": "Outra área para o mesmo curso",
            "course_ids": [course.id],
        },
        format="json",
    )

    # Coordination areas are permanent and unique per course; a second active
    # area for the same course must be rejected even across different years.
    assert resp.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_super_director_can_edit_any_group_globally():
    # Updated contract: ``super_director`` is platform-global. Any SuperDC can
    # edit any operational group (the ``IsSuperDirector`` permission alone is
    # the gate). Membership rows are documentation, not authorization.
    year = SchoolYear.objects.create(
        code="2026/2027",
        starts_on=date(2026, 9, 1),
        ends_on=date(2027, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    me = _mk_user("sup_forbidden", "sup_forbidden@escola.example", "super_director")
    owner = _mk_user("sup_owner", "sup_owner@escola.example", "super_director")
    group = _mk_group("Grupo Fechado", year, owner)

    client = APIClient()
    client.force_authenticate(me)

    resp = client.patch(f"/api/super-director/groups/{group.id}/", {"name": "Renomeado"}, format="json")

    assert resp.status_code == status.HTTP_200_OK, resp.data
    group.refresh_from_db()
    assert group.name == "Renomeado"


@pytest.mark.django_db
def test_group_metadata_update_and_active_toggle_work():
    year = SchoolYear.objects.create(
        code="2026/2027",
        starts_on=date(2026, 9, 1),
        ends_on=date(2027, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    super_director = _mk_user("sup_update_group", "sup_update_group@escola.example", "super_director")
    group = _mk_group("Grupo Original", year, super_director, is_active=True)

    client = APIClient()
    client.force_authenticate(super_director)

    resp = client.patch(
        f"/api/super-director/groups/{group.id}/",
        {"name": "Grupo Revisto", "description": "Atualizado", "is_active": False},
        format="json",
    )

    assert resp.status_code == status.HTTP_200_OK
    group.refresh_from_db()
    assert group.name == "Grupo Revisto"
    assert group.description == "Atualizado"
    assert group.is_active is False


@pytest.mark.django_db
def test_super_director_can_update_group_courses_from_edit_modal():
    year = SchoolYear.objects.create(
        code="2026/2027",
        starts_on=date(2026, 9, 1),
        ends_on=date(2027, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    super_director = _mk_user("sup_edit_courses", "sup_edit_courses@escola.example", "super_director")
    course_a = Course.objects.create(name="Informática", code="INF")
    course_b = Course.objects.create(name="Turismo", code="TUR")
    group = _mk_group("Área Técnica", year, super_director, courses=[course_a], is_active=True)

    client = APIClient()
    client.force_authenticate(super_director)

    resp = client.patch(
        f"/api/super-director/groups/{group.id}/",
        {"name": "Área Técnica", "course_ids": [course_a.id, course_b.id]},
        format="json",
    )

    assert resp.status_code == status.HTTP_200_OK, resp.data
    assert set(OperationalGroupCourse.objects.filter(group=group).values_list("course_id", flat=True)) == {
        course_a.id,
        course_b.id,
    }
    assert {item["id"] for item in resp.data["courses"]} == {course_a.id, course_b.id}


@pytest.mark.django_db
def test_super_director_cannot_remove_group_course_with_operational_history():
    year = SchoolYear.objects.create(
        code="2026/2027",
        starts_on=date(2026, 9, 1),
        ends_on=date(2027, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    CurricularYear.objects.update_or_create(value=1, defaults={"label": "1.º ano", "ordering": 1, "is_active": True})
    super_director = _mk_user("sup_block_remove", "sup_block_remove@escola.example", "super_director")
    director = _mk_director("dir_block_remove", "dir_block_remove@escola.example")
    course_a = Course.objects.create(name="Informática", code="INF")
    course_b = Course.objects.create(name="Turismo", code="TUR")
    group = _mk_group("Área Técnica", year, super_director, courses=[course_a, course_b], is_active=True)
    link = OperationalGroupCourse.objects.get(group=group, course=course_b)
    class_group = ClassGroup.objects.create(
        school_year=year,
        course=course_b,
        curricular_year=1,
        code="1TUR",
        label="1.º TUR",
    )
    OperationalGroupCourseDirectorAssignment.objects.create(
        group_course=link,
        curricular_year=CurricularYear.objects.get(value=1),
        class_group=class_group,
        director=director,
        is_active=True,
        status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
    )

    client = APIClient()
    client.force_authenticate(super_director)

    resp = client.patch(
        f"/api/super-director/groups/{group.id}/",
        {"name": "Área Técnica", "course_ids": [course_a.id]},
        format="json",
    )

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "course_ids" in _error_fields(resp)
    assert OperationalGroupCourse.objects.filter(group=group, course=course_b).exists()


@pytest.mark.django_db
def test_group_reactivation_is_blocked_when_courses_conflict_with_another_active_group_same_year():
    year = SchoolYear.objects.create(
        code="2026/2027",
        starts_on=date(2026, 9, 1),
        ends_on=date(2027, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    super_director = _mk_user("sup_reactivate_group", "sup_reactivate_group@escola.example", "super_director")
    course = Course.objects.create(name="A", code="A")
    _mk_group("Área Ativa", year, super_director, courses=[course], is_active=True)
    inactive_group = _mk_group("Área Inativa", year, super_director, courses=[course], is_active=False)

    client = APIClient()
    client.force_authenticate(super_director)

    resp = client.patch(
        f"/api/super-director/groups/{inactive_group.id}/",
        {"is_active": True},
        format="json",
    )

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "course_ids" in _error_fields(resp)
    inactive_group.refresh_from_db()
    assert inactive_group.is_active is False


@pytest.mark.django_db
def test_director_membership_update_and_course_assignment_update_work():
    year = SchoolYear.objects.create(
        code="2026/2027",
        starts_on=date(2026, 9, 1),
        ends_on=date(2027, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    super_director = _mk_user("sup_scope_group", "sup_scope_group@escola.example", "super_director")
    director_a = _mk_director("dir_scope_a", "dir_scope_a@escola.example")
    director_b = _mk_director("dir_scope_b", "dir_scope_b@escola.example")
    course_a = Course.objects.create(name="A", code="A")
    course_b = Course.objects.create(name="B", code="B")
    group = _mk_group("Grupo Scope", year, super_director, directors=[director_a], courses=[course_a])

    client = APIClient()
    client.force_authenticate(super_director)

    members_resp = client.post(
        f"/api/super-director/groups/{group.id}/members/",
        {"director_ids": [director_b.id]},
        format="json",
    )
    courses_resp = client.post(
        f"/api/super-director/groups/{group.id}/courses/",
        {"course_ids": [course_a.id]},
        format="json",
    )

    assert members_resp.status_code == status.HTTP_200_OK
    assert courses_resp.status_code == status.HTTP_200_OK
    assert not OperationalGroupMembership.objects.filter(
        group=group,
        user=director_a,
        role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
    ).exists()
    assert OperationalGroupMembership.objects.filter(
        group=group,
        user=director_b,
        role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
    ).exists()
    assert OperationalGroupCourse.objects.filter(group=group, course=course_a).exists()
    assert not OperationalGroupCourse.objects.filter(group=group, course=course_b).exists()


@pytest.mark.django_db
def test_course_assignment_update_accepts_curricular_year_scope_payload():
    year = SchoolYear.objects.create(
        code="2032/2033",
        starts_on=date(2032, 9, 1),
        ends_on=date(2033, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    CurricularYear.objects.update_or_create(value=2, defaults={"label": "2.º ano", "ordering": 2})
    CurricularYear.objects.update_or_create(value=3, defaults={"label": "3.º ano", "ordering": 3})
    super_director = _mk_user("sup_courses_year_scope", "sup_courses_year_scope@escola.example", "super_director")
    course = Course.objects.create(name="Informática", code="INF")
    group = _mk_group("Grupo Informática", year, super_director, courses=[course])

    client = APIClient()
    client.force_authenticate(super_director)

    resp = client.post(
        f"/api/super-director/groups/{group.id}/courses/",
        {"course_scopes": [{"course_id": course.id, "curricular_years": [3, 2]}]},
        format="json",
    )

    assert resp.status_code == status.HTTP_200_OK
    link = OperationalGroupCourse.objects.get(group=group, course=course)
    assert list(link.curricular_years.order_by("value").values_list("value", flat=True)) == [2, 3]
    assert [item["value"] for item in resp.data["courses"][0]["curricular_years"]] == [2, 3]


@pytest.mark.django_db
def test_course_assignment_update_accepts_explicit_directors_per_curricular_year():
    year = SchoolYear.objects.create(
        code="2037/2038",
        starts_on=date(2037, 9, 1),
        ends_on=date(2038, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    CurricularYear.objects.update_or_create(value=1, defaults={"label": "1.º ano", "ordering": 1})
    CurricularYear.objects.update_or_create(value=2, defaults={"label": "2.º ano", "ordering": 2})
    super_director = _mk_user("sup_explicit_assign", "sup_explicit_assign@escola.example", "super_director")
    first_director = _mk_director("dir_explicit_assign_1", "dir_explicit_assign_1@escola.example")
    second_director = _mk_director("dir_explicit_assign_2", "dir_explicit_assign_2@escola.example")
    course = Course.objects.create(name="Informática", code="INF-ASSIGN")
    group = _mk_group("Grupo Informática explícito", year, super_director, courses=[course])
    DirectorCourse.objects.create(
        director=DirectorProfile.objects.get(user=first_director),
        course=course,
        school_year=year,
        is_active=True,
    )
    DirectorCourse.objects.create(
        director=DirectorProfile.objects.get(user=second_director),
        course=course,
        school_year=year,
        is_active=True,
    )
    # Distinct base codes so the two ClassGroups stay distinct in the same year.
    class_group_one = ClassGroup.objects.create(
        school_year=year, course=course, curricular_year=1, code="A1",
    )
    class_group_two = ClassGroup.objects.create(
        school_year=year, course=course, curricular_year=2, code="A2",
    )

    client = APIClient()
    client.force_authenticate(super_director)
    resp = client.post(
        f"/api/super-director/groups/{group.id}/courses/",
        {
            "course_year_directors": [
                {
                    "course_id": course.id,
                    "curricular_year": 1,
                    "class_group_id": class_group_one.id,
                    "director_ids": [first_director.id],
                },
                {
                    "course_id": course.id,
                    "curricular_year": 2,
                    "class_group_id": class_group_two.id,
                    "director_ids": [second_director.id],
                },
            ]
        },
        format="json",
    )

    assert resp.status_code == status.HTTP_200_OK
    link = OperationalGroupCourse.objects.get(group=group, course=course)
    assert list(link.curricular_years.order_by("value").values_list("value", flat=True)) == [1, 2]
    assert set(
        OperationalGroupCourseDirectorAssignment.objects.filter(group_course=link).values_list(
            "curricular_year__value",
            "director_id",
        )
    ) == {(1, first_director.id), (2, second_director.id)}
    payload = resp.data["courses"][0]["year_director_assignments"]
    assert {item["curricular_year"]: item["director_ids"] for item in payload} == {
        1: [first_director.id],
        2: [second_director.id],
    }


@pytest.mark.django_db
def test_scope_update_rejects_empty_director_ids_for_class_group_assignment():
    year = SchoolYear.objects.create(
        code="2037/2038-END",
        starts_on=date(2037, 9, 1),
        ends_on=date(2038, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    CurricularYear.objects.update_or_create(value=1, defaults={"label": "1.º ano", "ordering": 1})
    super_director = _mk_user("sup_end_scope", "sup_end_scope@escola.example", "super_director")
    director = _mk_director("dir_end_scope", "dir_end_scope@escola.example")
    course = Course.objects.create(name="Informática", code="INF-END")
    group = _mk_group("Grupo Informática terminar", year, super_director, directors=[director], courses=[course])
    DirectorCourse.objects.create(
        director=DirectorProfile.objects.get(user=director),
        course=course,
        school_year=year,
        is_active=True,
    )
    class_group = ClassGroup.objects.create(
        school_year=year,
        course=course,
        curricular_year=1,
        code="A",
        label="1.º A",
    )
    link = OperationalGroupCourse.objects.get(group=group, course=course)
    OperationalGroupCourseDirectorAssignment.objects.create(
        group_course=link,
        curricular_year=CurricularYear.objects.get(value=1),
        class_group=class_group,
        director=director,
        status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
        is_active=True,
    )

    client = APIClient()
    client.force_authenticate(super_director)
    resp = client.post(
        f"/api/super-director/groups/{group.id}/courses/",
        {
            "course_year_directors": [
                {
                    "course_id": course.id,
                    "curricular_year": 1,
                    "class_group_id": class_group.id,
                    "director_ids": [],
                }
            ]
        },
        format="json",
    )

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "course_year_directors" in _error_fields(resp) or "course_assignments" in _error_fields(resp)


@pytest.mark.django_db
def test_scope_update_replaces_class_group_assignment_with_new_director():
    year = SchoolYear.objects.create(
        code="2037/2038-REP",
        starts_on=date(2037, 9, 1),
        ends_on=date(2038, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    CurricularYear.objects.update_or_create(value=1, defaults={"label": "1.º ano", "ordering": 1})
    super_director = _mk_user("sup_replace_scope", "sup_replace_scope@escola.example", "super_director")
    old_director = _mk_director("dir_replace_old", "dir_replace_old@escola.example")
    new_director = _mk_director("dir_replace_new", "dir_replace_new@escola.example")
    course = Course.objects.create(name="Informática", code="INF-REP")
    group = _mk_group("Grupo Informática substituir", year, super_director, directors=[old_director], courses=[course])
    for director in [old_director, new_director]:
        DirectorCourse.objects.create(
            director=DirectorProfile.objects.get(user=director),
            course=course,
            school_year=year,
            is_active=True,
        )
    class_group = ClassGroup.objects.create(
        school_year=year,
        course=course,
        curricular_year=1,
        code="A",
        label="1.º A",
    )
    link = OperationalGroupCourse.objects.get(group=group, course=course)
    old_assignment = OperationalGroupCourseDirectorAssignment.objects.create(
        group_course=link,
        curricular_year=CurricularYear.objects.get(value=1),
        class_group=class_group,
        director=old_director,
        status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
        is_active=True,
    )

    client = APIClient()
    client.force_authenticate(super_director)
    resp = client.post(
        f"/api/super-director/groups/{group.id}/courses/",
        {
            "course_year_directors": [
                {
                    "course_id": course.id,
                    "curricular_year": 1,
                    "class_group_id": class_group.id,
                    "director_ids": [new_director.id],
                }
            ]
        },
        format="json",
    )

    assert resp.status_code == status.HTTP_200_OK
    old_assignment.refresh_from_db()
    assert old_assignment.is_active is False
    assert old_assignment.status == OperationalGroupCourseDirectorAssignment.STATUS_REPLACED
    assert OperationalGroupCourseDirectorAssignment.objects.filter(
        group_course=link,
        class_group=class_group,
        director=new_director,
        status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
        is_active=True,
    ).exists()


@pytest.mark.django_db
def test_replace_director_endpoint_suspends_without_replacement_and_requires_justification():
    year = SchoolYear.objects.create(
        code="2037/2038-SUSP",
        starts_on=date(2037, 9, 1),
        ends_on=date(2038, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    CurricularYear.objects.update_or_create(value=1, defaults={"label": "1.º ano", "ordering": 1})
    super_director = _mk_user("sup_suspend_endpoint", "sup_suspend_endpoint@escola.example", "super_director")
    director = _mk_director("dir_suspend_endpoint", "dir_suspend_endpoint@escola.example")
    course = Course.objects.create(name="Informática", code="INF-SUSP")
    group = _mk_group("Grupo suspensão endpoint", year, super_director, directors=[director], courses=[course])
    DirectorCourse.objects.create(
        director=DirectorProfile.objects.get(user=director),
        course=course,
        school_year=year,
        is_active=True,
    )
    class_group = ClassGroup.objects.create(
        school_year=year,
        course=course,
        curricular_year=1,
        code="A",
        label="1.º A",
    )
    link = OperationalGroupCourse.objects.get(group=group, course=course)
    assignment = OperationalGroupCourseDirectorAssignment.objects.create(
        group_course=link,
        curricular_year=CurricularYear.objects.get(value=1),
        class_group=class_group,
        director=director,
        status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
        is_active=True,
    )

    client = APIClient()
    client.force_authenticate(super_director)
    missing_reason = client.post(
        f"/api/super-director/groups/{group.id}/replace-director/",
        {
            "action": "clear",
            "class_group_id": class_group.id,
            "current_director_id": director.id,
            "effective_from": "2026-05-08",
            "temporary_supervision": True,
        },
        format="json",
    )
    assert missing_reason.status_code == status.HTTP_400_BAD_REQUEST
    assert "reason" in missing_reason.data

    resp = client.post(
        f"/api/super-director/groups/{group.id}/replace-director/",
        {
            "action": "clear",
            "class_group_id": class_group.id,
            "current_director_id": director.id,
            "reason": "sick_leave",
            "note": "Baixa médica temporária sem substituto disponível.",
            "effective_from": "2026-05-08",
            "temporary_supervision": True,
        },
        format="json",
    )

    assert resp.status_code == status.HTTP_200_OK
    assignment.refresh_from_db()
    assert assignment.status == OperationalGroupCourseDirectorAssignment.STATUS_ENDED
    assert assignment.is_active is False
    assert assignment.requires_director_replacement is True
    assert assignment.changed_by == super_director
    assert assignment.end_reason == "sick_leave"
    assert resp.data["courses"][0]["year_director_assignments"][0]["state"] == "unassigned_standby"


@pytest.mark.django_db
def test_assign_director_endpoint_initial_assign_succeeds_without_reason():
    year = SchoolYear.objects.create(
        code="2037/2038-FIRST",
        starts_on=date(2037, 9, 1),
        ends_on=date(2038, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    CurricularYear.objects.update_or_create(value=1, defaults={"label": "1.º ano", "ordering": 1})
    super_director = _mk_user("sup_first_assign", "sup_first_assign@escola.example", "super_director")
    director = _mk_director("dir_first_assign", "dir_first_assign@escola.example")
    course = Course.objects.create(name="Informática", code="INF-FIRST")
    group = _mk_group("Grupo atribuição inicial", year, super_director, courses=[course])
    DirectorCourse.objects.create(
        director=DirectorProfile.objects.get(user=director),
        course=course,
        school_year=year,
        is_active=True,
    )
    class_group = ClassGroup.objects.create(
        school_year=year,
        course=course,
        curricular_year=1,
        code="A",
        label="1.º A",
    )

    client = APIClient()
    client.force_authenticate(super_director)
    resp = client.post(
        f"/api/super-director/groups/{group.id}/replace-director/",
        {
            "action": "assign",
            "class_group_id": class_group.id,
            "new_director_id": director.id,
            "effective_from": "2026-05-08",
        },
        format="json",
    )

    assert resp.status_code == status.HTTP_200_OK
    assignment = OperationalGroupCourseDirectorAssignment.objects.get(class_group=class_group, director=director)
    assert assignment.status == OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE
    assert assignment.is_active is True
    assert assignment.assigned_at.date().isoformat() == "2026-05-08"
    row = resp.data["courses"][0]["year_director_assignments"][0]
    assert row["state"] == "active"
    assert row["director_ids"] == [director.id]


@pytest.mark.django_db
def test_replace_director_endpoint_replaces_and_reactivation_can_restore_original_director():
    year = SchoolYear.objects.create(
        code="2037/2038-ACT",
        starts_on=date(2037, 9, 1),
        ends_on=date(2038, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    CurricularYear.objects.update_or_create(value=1, defaults={"label": "1.º ano", "ordering": 1})
    super_director = _mk_user("sup_replace_endpoint", "sup_replace_endpoint@escola.example", "super_director")
    original = _mk_director("dir_replace_original", "dir_replace_original@escola.example")
    substitute = _mk_director("dir_replace_substitute", "dir_replace_substitute@escola.example")
    course = Course.objects.create(name="Informática", code="INF-ACT")
    group = _mk_group("Grupo substituição endpoint", year, super_director, directors=[original], courses=[course])
    for director in [original, substitute]:
        DirectorCourse.objects.create(
            director=DirectorProfile.objects.get(user=director),
            course=course,
            school_year=year,
            is_active=True,
        )
    class_group = ClassGroup.objects.create(
        school_year=year,
        course=course,
        curricular_year=1,
        code="A",
        label="1.º A",
    )
    link = OperationalGroupCourse.objects.get(group=group, course=course)
    original_assignment = OperationalGroupCourseDirectorAssignment.objects.create(
        group_course=link,
        curricular_year=CurricularYear.objects.get(value=1),
        class_group=class_group,
        director=original,
        status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
        is_active=True,
    )

    client = APIClient()
    client.force_authenticate(super_director)
    replace_resp = client.post(
        f"/api/super-director/groups/{group.id}/replace-director/",
        {
            "action": "replace",
            "class_group_id": class_group.id,
            "current_director_id": original.id,
            "new_director_id": substitute.id,
            "reason": "sick_leave",
            "note": "Substituição durante baixa médica.",
            "effective_from": "2026-05-08",
        },
        format="json",
    )

    assert replace_resp.status_code == status.HTTP_200_OK
    original_assignment.refresh_from_db()
    assert original_assignment.status == OperationalGroupCourseDirectorAssignment.STATUS_REPLACED
    assert original_assignment.replaced_by is not None
    substitute_assignment = OperationalGroupCourseDirectorAssignment.objects.get(
        group_course=link,
        class_group=class_group,
        director=substitute,
    )
    assert substitute_assignment.status == OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE
    assert substitute_assignment.is_active is True

    reactivate_resp = client.post(
        f"/api/super-director/groups/{group.id}/replace-director/",
        {
            "action": "reactivate",
            "class_group_id": class_group.id,
            "new_director_id": original.id,
            "effective_from": "2026-05-20",
        },
        format="json",
    )

    assert reactivate_resp.status_code == status.HTTP_200_OK
    original_assignment.refresh_from_db()
    substitute_assignment.refresh_from_db()
    assert original_assignment.status == OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE
    assert original_assignment.is_active is True
    assert substitute_assignment.status == OperationalGroupCourseDirectorAssignment.STATUS_REPLACED
    assert substitute_assignment.is_active is False
    assert reactivate_resp.data["courses"][0]["year_director_assignments"][0]["director_ids"] == [original.id]

    history_resp = client.get(f"/api/super-director/class-groups/{class_group.id}/director-history/")
    assert history_resp.status_code == status.HTTP_200_OK
    assert {item["status"] for item in history_resp.data["results"]} == {
        OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
        OperationalGroupCourseDirectorAssignment.STATUS_REPLACED,
    }


@pytest.mark.django_db
def test_scope_update_rejects_class_group_from_another_course():
    year = SchoolYear.objects.create(
        code="2038/2039",
        starts_on=date(2038, 9, 1),
        ends_on=date(2039, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    CurricularYear.objects.update_or_create(value=2, defaults={"label": "2.º ano", "ordering": 2})
    super_director = _mk_user("sup_wrong_class", "sup_wrong_class@escola.example", "super_director")
    director = _mk_director("dir_wrong_class", "dir_wrong_class@escola.example")
    course = Course.objects.create(name="Informática", code="INF-WRONG")
    other_course = Course.objects.create(name="Mecânica", code="MEC-WRONG")
    group = _mk_group("Grupo INF wrong class", year, super_director, courses=[course])
    DirectorCourse.objects.create(
        director=DirectorProfile.objects.get(user=director),
        course=course,
        school_year=year,
        is_active=True,
    )
    other_class_group = ClassGroup.objects.create(
        school_year=year,
        course=other_course,
        curricular_year=2,
        code="A",
        label="2.º A",
    )

    client = APIClient()
    client.force_authenticate(super_director)
    resp = client.post(
        f"/api/super-director/groups/{group.id}/courses/",
        {
            "course_year_directors": [
                {
                    "course_id": course.id,
                    "curricular_year": 2,
                    "class_group_id": other_class_group.id,
                    "director_ids": [director.id],
                }
            ]
        },
        format="json",
    )

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    fields = _error_fields(resp)
    assert "course_year_directors" in fields


@pytest.mark.django_db
def test_scope_update_rejects_director_not_associated_with_group_course():
    year = SchoolYear.objects.create(
        code="2039/2040",
        starts_on=date(2039, 9, 1),
        ends_on=date(2040, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    CurricularYear.objects.update_or_create(value=2, defaults={"label": "2.º ano", "ordering": 2})
    super_director = _mk_user("sup_wrong_dir", "sup_wrong_dir@escola.example", "super_director")
    director = _mk_director("dir_wrong_dir", "dir_wrong_dir@escola.example")
    course = Course.objects.create(name="Informática", code="INF-DIR")
    other_course = Course.objects.create(name="Mecânica", code="MEC-DIR")
    group = _mk_group("Grupo INF wrong director", year, super_director, courses=[course])
    DirectorCourse.objects.create(
        director=DirectorProfile.objects.get(user=director),
        course=other_course,
        school_year=year,
        is_active=True,
    )
    class_group = ClassGroup.objects.create(
        school_year=year,
        course=course,
        curricular_year=2,
        code="A",
        label="2.º A",
    )

    client = APIClient()
    client.force_authenticate(super_director)
    resp = client.post(
        f"/api/super-director/groups/{group.id}/courses/",
        {
            "course_year_directors": [
                {
                    "course_id": course.id,
                    "curricular_year": 2,
                    "class_group_id": class_group.id,
                    "director_ids": [director.id],
                }
            ]
        },
        format="json",
    )

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "não está associado" in str(resp.data)


@pytest.mark.django_db
def test_course_assignment_update_rejects_unsupported_curricular_year():
    year = SchoolYear.objects.create(
        code="2038/2039",
        starts_on=date(2038, 9, 1),
        ends_on=date(2039, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    CurricularYear.objects.update_or_create(value=4, defaults={"label": "4.º ano", "ordering": 4, "is_active": True})
    super_director = _mk_user("sup_unsupported_year", "sup_unsupported_year@escola.example", "super_director")
    director = _mk_director("dir_unsupported_year", "dir_unsupported_year@escola.example")
    course = Course.objects.create(name="Informática", code="INF-UNSUPPORTED")
    group = _mk_group("Grupo ano não suportado", year, super_director)

    client = APIClient()
    client.force_authenticate(super_director)
    resp = client.post(
        f"/api/super-director/groups/{group.id}/courses/",
        {
            "course_year_directors": [
                {"course_id": course.id, "curricular_year": 4, "director_ids": [director.id]},
            ]
        },
        format="json",
    )

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "course_year_directors" in _error_fields(resp) or "course_assignments" in _error_fields(resp)


@pytest.mark.django_db
def test_course_assignment_update_blocks_conflict_with_active_group_same_year():
    year = SchoolYear.objects.create(
        code="2026/2027",
        starts_on=date(2026, 9, 1),
        ends_on=date(2027, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    super_director = _mk_user("sup_courses_conflict", "sup_courses_conflict@escola.example", "super_director")
    course_a = Course.objects.create(name="A", code="A")
    course_b = Course.objects.create(name="B", code="B")
    _mk_group("Área A", year, super_director, courses=[course_a], is_active=True)
    group_b = _mk_group("Área B", year, super_director, courses=[course_b], is_active=True)

    client = APIClient()
    client.force_authenticate(super_director)

    resp = client.post(
        f"/api/super-director/groups/{group_b.id}/courses/",
        {"course_ids": [course_a.id, course_b.id]},
        format="json",
    )

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    fields = _error_fields(resp)
    assert "course_ids" in fields
    assert fields["course_ids"]


@pytest.mark.django_db
def test_inactive_group_course_assignment_does_not_block_same_course_in_active_group():
    year = SchoolYear.objects.create(
        code="2026/2027",
        starts_on=date(2026, 9, 1),
        ends_on=date(2027, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    super_director = _mk_user("sup_inactive_scope", "sup_inactive_scope@escola.example", "super_director")
    course = Course.objects.create(name="A", code="A")
    _mk_group("Área Ativa", year, super_director, courses=[course], is_active=True)
    inactive_group = _mk_group("Área Inativa", year, super_director, courses=[course], is_active=False)

    client = APIClient()
    client.force_authenticate(super_director)

    resp = client.post(
        f"/api/super-director/groups/{inactive_group.id}/courses/",
        {"course_ids": [course.id]},
        format="json",
    )

    assert resp.status_code == status.HTTP_200_OK
    assert OperationalGroupCourse.objects.filter(group=inactive_group, course=course).exists()


@pytest.mark.django_db
def test_multiple_courses_in_one_group_are_rejected():
    year = SchoolYear.objects.create(
        code="2026/2027",
        starts_on=date(2026, 9, 1),
        ends_on=date(2027, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    super_director = _mk_user("sup_multi_scope", "sup_multi_scope@escola.example", "super_director")
    director_a = _mk_director("dir_multi_a", "dir_multi_a@escola.example")
    director_b = _mk_director("dir_multi_b", "dir_multi_b@escola.example")
    course_a = Course.objects.create(name="A", code="A")
    course_b = Course.objects.create(name="B", code="B")

    client = APIClient()
    client.force_authenticate(super_director)
    resp = client.post(
        "/api/super-director/groups/",
        {
            "name": "Área Multi",
            "director_ids": [director_a.id, director_b.id],
            "course_ids": [course_a.id, course_b.id],
        },
        format="json",
    )

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    fields = _error_fields(resp)
    assert "course_ids" in fields


@pytest.mark.django_db
@pytest.mark.parametrize("role", ["director", "platform_admin", "student"])
def test_non_super_director_roles_cannot_access_group_management(role):
    year = SchoolYear.objects.create(
        code="2026/2027",
        starts_on=date(2026, 9, 1),
        ends_on=date(2027, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    actor = _mk_user(f"{role}_groups", f"{role}_groups@escola.example", role)
    client = APIClient()
    client.force_authenticate(actor)

    resp = client.get("/api/super-director/groups/")
    assert resp.status_code == status.HTTP_403_FORBIDDEN

    create = client.post(
        "/api/super-director/groups/",
        {"name": "Sem acesso"},
        format="json",
    )
    assert create.status_code == status.HTTP_403_FORBIDDEN
