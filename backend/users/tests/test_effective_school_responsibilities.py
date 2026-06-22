from datetime import date

import pytest
from rest_framework.test import APIClient

from users.models import (
    Course,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolResponsibility,
    SchoolYear,
    User,
)
from users.services.acting_context import (
    DIRECTOR_CONTEXT,
    SUPER_DIRECTOR_CONTEXT,
    get_allowed_acting_contexts,
    has_responsibility,
)
from users.services.school_responsibilities import (
    get_effective_school_responsibilities,
    has_effective_school_responsibility,
)
from users.utils.course_scopes import get_course_ids_for_context


def _seed_super_director_with_director_ogm():
    from tests.helpers.director_scope import assign_director_to_course

    year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Curso Informática", code="INF")
    user = User.objects.create_user(
        username="sd_inf",
        email="sd_inf@escola.example",
        password="pass",
        role="super_director",
    )
    group = OperationalGroup.objects.create(name="Grupo INF", is_active=True)
    OperationalGroupMembership.objects.create(
        group=group,
        user=user,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    OperationalGroupCourse.objects.create(group=group, course=course)
    assign_director_to_course(
        user,
        course,
        school_year=year,
        curricular_year=2,
        class_group_code=f"2A-{course.code}",
        group_name="Grupo INF",
    )
    return user, year, course


@pytest.mark.django_db
def test_effective_responsibilities_include_director_from_ogm_without_explicit_row():
    user, _, _ = _seed_super_director_with_director_ogm()

    effective = get_effective_school_responsibilities(user)

    assert SchoolResponsibility.RESPONSIBILITY_DIRECTOR in effective
    assert SchoolResponsibility.RESPONSIBILITY_SUPER_DIRECTOR in effective
    assert has_effective_school_responsibility(user, "director") is True
    assert has_effective_school_responsibility(user, "super_director") is True


@pytest.mark.django_db
def test_effective_responsibilities_respect_explicit_inactive_director_row():
    user, _, _ = _seed_super_director_with_director_ogm()
    SchoolResponsibility.objects.create(
        user=user,
        responsibility=SchoolResponsibility.RESPONSIBILITY_DIRECTOR,
        is_active=False,
    )

    effective = get_effective_school_responsibilities(user)

    assert "director" not in effective, "explicit is_active=False must veto inference"
    assert has_effective_school_responsibility(user, "director") is False
    assert "super_director" in effective


@pytest.mark.django_db
def test_super_director_without_director_evidence_does_not_get_director_context():
    year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Curso Informática", code="INF")
    user = User.objects.create_user(
        username="sd_only",
        email="sd_only@escola.example",
        password="pass",
        role="super_director",
    )
    group = OperationalGroup.objects.create(name="Grupo INF", is_active=True)
    OperationalGroupMembership.objects.create(
        group=group,
        user=user,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    OperationalGroupCourse.objects.create(group=group, course=course)

    effective = get_effective_school_responsibilities(user)

    assert "director" not in effective
    assert "super_director" in effective


@pytest.mark.django_db
def test_acting_context_allows_director_when_ogm_director_exists():
    user, _, _ = _seed_super_director_with_director_ogm()

    allowed = get_allowed_acting_contexts(user)
    assert DIRECTOR_CONTEXT in allowed
    assert SUPER_DIRECTOR_CONTEXT in allowed
    assert has_responsibility(user, DIRECTOR_CONTEXT) is True
    assert has_responsibility(user, SUPER_DIRECTOR_CONTEXT) is True


@pytest.mark.django_db
def test_director_scope_returns_all_assigned_courses_for_super_director_acting_as_director():
    from tests.helpers.director_scope import assign_director_to_course

    user, year, course = _seed_super_director_with_director_ogm()
    foreign_course = Course.objects.create(name="Turismo", code="TUR")
    assign_director_to_course(
        user,
        foreign_course,
        school_year=year,
        curricular_year=2,
        class_group_code=f"2A-{foreign_course.code}",
        group_name="Grupo TUR Antigo",
    )

    # Coordination areas are permanent: both groups stay in scope for the
    # director, regardless of which school_year the request asks for.
    course_ids = get_course_ids_for_context(user, DIRECTOR_CONTEXT, school_year="2025/2026")

    assert course_ids == {course.id, foreign_course.id}


@pytest.mark.django_db
def test_me_endpoint_advertises_both_contexts_without_explicit_responsibility_rows():
    user, _, _ = _seed_super_director_with_director_ogm()
    client = APIClient()
    client.force_authenticate(user)

    resp = client.get("/api/me/")

    assert resp.status_code == 200
    codes = {entry["code"] for entry in resp.data.get("allowed_contexts") or []}
    assert codes == {"director", "super_director"}


@pytest.mark.django_db
def test_me_endpoint_honors_preferred_director_when_inferred_responsibility_exists():
    user, _, _ = _seed_super_director_with_director_ogm()
    user.preferred_staff_context = "director"
    user.save(update_fields=["preferred_staff_context"])
    client = APIClient()
    client.force_authenticate(user)

    resp = client.get("/api/me/")

    assert resp.status_code == 200
    assert resp.data["preferred_staff_context"] == "director"
    assert resp.data["active_context"] == {
        "code": "director",
        "label": "Diretor de Curso",
        "source": "preferred_staff_context",
    }


@pytest.mark.django_db
def test_super_director_remains_available_when_acting_as_director_via_preference():
    user, _, _ = _seed_super_director_with_director_ogm()
    user.preferred_staff_context = "director"
    user.save(update_fields=["preferred_staff_context"])
    client = APIClient()
    client.force_authenticate(user)

    resp = client.get("/api/me/")

    codes = {entry["code"] for entry in resp.data.get("allowed_contexts") or []}
    assert {"director", "super_director"} <= codes


@pytest.mark.django_db
def test_acting_context_header_director_is_accepted_for_super_director_with_director_ogm():
    user, year, course = _seed_super_director_with_director_ogm()
    client = APIClient()
    client.force_authenticate(user)

    resp = client.get(
        "/api/dashboard/operations/",
        {"school_year": year.code},
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert resp.status_code == 200
    scope = resp.data["scope"]
    assert scope["school_year"] == year.code
    assert [c["id"] for c in scope["courses"]] == [course.id]


@pytest.mark.django_db
def test_acting_context_header_director_is_rejected_when_no_director_evidence():
    year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Curso Informática", code="INF")
    user = User.objects.create_user(
        username="sd_supervisor_only",
        email="sd_supervisor_only@escola.example",
        password="pass",
        role="super_director",
    )
    group = OperationalGroup.objects.create(name="Grupo INF", is_active=True)
    OperationalGroupMembership.objects.create(
        group=group,
        user=user,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    OperationalGroupCourse.objects.create(group=group, course=course)

    client = APIClient()
    client.force_authenticate(user)
    resp = client.get(
        "/api/dashboard/operations/",
        {"school_year": year.code},
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert resp.status_code == 200
    assert resp.data["scope"]["school_year"] == year.code
    # The "director" header is rejected (no DC evidence) and falls back to the
    # legacy super_director context. SuperDC has platform-global scope, so the
    # dashboard exposes every course — including the one the user happens to
    # supervise. The course id must be present, but additional courses are
    # allowed by the global contract.
    course_ids_in_scope = {c["id"] for c in resp.data["scope"]["courses"]}
    assert course.id in course_ids_in_scope
    assert has_responsibility(user, DIRECTOR_CONTEXT) is False
