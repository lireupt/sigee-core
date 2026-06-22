"""End-to-end coverage for the new ``director_operational_state``.

Targets the three states the frontend depends on:
- ``no_course_scope``: DC identity but no ``OperationalGroupMembership``
- ``no_class_scope``: membership exists but no active per-class assignment
- ``operational``: at least one active assignment with explicit ``class_group``

Plus the SIGEE invariants the migration / constraint enforce:
- legacy ``class_group=NULL`` rows do NOT expand into per-class assignments
- ``is_active=True AND status='active' AND class_group IS NULL`` is rejected
- a single class can never have more than one active DC
"""

from __future__ import annotations

from datetime import date

import pytest
from django.db.utils import IntegrityError
from rest_framework import status as http_status
from rest_framework.test import APIClient

from users.models import (
    ClassGroup,
    Course,
    CurricularYear,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupCourseDirectorAssignment,
    OperationalGroupMembership,
    SchoolResponsibility,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    User,
)
from users.services.director_state import (
    WAITING_NO_CLASS_SCOPE,
    WAITING_NO_COURSE_SCOPE,
    resolve_director_operational_state,
)


@pytest.fixture
def school_year(db):
    return SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )


@pytest.fixture
def course(db):
    return Course.objects.create(name="TGPSI", code="GPSI")


@pytest.fixture
def director(db, course):
    user = User.objects.create_user(
        username="dc_state_user",
        email="dc_state_user@escola.example",
        password="pass",
        role="director",
    )
    SchoolResponsibility.objects.create(
        user=user,
        responsibility=SchoolResponsibility.RESPONSIBILITY_DIRECTOR,
        is_active=True,
    )
    return user


def _join_group(user, group, role):
    OperationalGroupMembership.objects.create(group=group, user=user, role_in_group=role)


def _make_group(course):
    group = OperationalGroup.objects.create(name="Grupo Inf", is_active=True)
    OperationalGroupCourse.objects.create(group=group, course=course)
    return group


def _ensure_curricular_year(value):
    year, _ = CurricularYear.objects.update_or_create(
        value=value,
        defaults={"label": f"{value}.º", "ordering": value, "is_active": True},
    )
    return year


def _assign_director(group, course, *, year_value, class_group, director):
    link = OperationalGroupCourse.objects.get(group=group, course=course)
    return OperationalGroupCourseDirectorAssignment.objects.create(
        group_course=link,
        curricular_year=_ensure_curricular_year(year_value),
        class_group=class_group,
        director=director,
        status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
        is_active=True,
    )


def _make_class_group(course, school_year, *, year_value=1, code="1A"):
    return ClassGroup.objects.create(
        school_year=school_year,
        course=course,
        curricular_year=year_value,
        code=code,
        label=f"{year_value}.º {code}",
    )


# ---------------------------------------------------------------------------
# Operational-state resolution
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_director_without_membership_reports_no_course_scope(director):
    state = resolve_director_operational_state(director)
    assert state is not None
    assert state["has_director_identity"] is True
    assert state["has_course_scope"] is False
    assert state["has_class_scope"] is False
    assert state["can_manage_students"] is False
    assert state["can_manage_assignments"] is False
    assert state["can_manage_daily_logs"] is False
    assert state["can_manage_companies"] is True
    assert state["waiting_reason"] == WAITING_NO_COURSE_SCOPE


@pytest.mark.django_db
def test_director_with_membership_only_reports_no_class_scope(director, course, school_year):
    group = _make_group(course)
    _join_group(director, group, OperationalGroupMembership.ROLE_DIRECTOR)
    # No per-class assignment is created — the Super Director has not
    # attributed any class yet.

    state = resolve_director_operational_state(director, school_year=school_year)
    assert state["has_course_scope"] is True
    assert state["has_class_scope"] is False
    assert state["can_manage_students"] is False
    assert state["waiting_reason"] == WAITING_NO_CLASS_SCOPE
    assert [item["id"] for item in state["assigned_courses"]] == [course.id]


@pytest.mark.django_db
def test_director_with_class_assignment_is_operational(director, course, school_year):
    group = _make_group(course)
    _join_group(director, group, OperationalGroupMembership.ROLE_DIRECTOR)
    class_group = _make_class_group(course, school_year)
    _assign_director(group, course, year_value=1, class_group=class_group, director=director)

    state = resolve_director_operational_state(director, school_year=school_year)
    assert state["has_course_scope"] is True
    assert state["has_class_scope"] is True
    assert state["can_manage_students"] is True
    assert state["can_manage_assignments"] is True
    assert state["can_manage_daily_logs"] is True
    assert state["waiting_reason"] is None
    assert [item["id"] for item in state["assigned_class_groups"]] == [class_group.id]


@pytest.mark.django_db
def test_super_director_does_not_inherit_director_capabilities(course, school_year):
    super_director = User.objects.create_user(
        username="sup_dc_inherit",
        email="sup_dc_inherit@escola.example",
        password="pass",
        role="super_director",
    )
    SchoolResponsibility.objects.create(
        user=super_director,
        responsibility=SchoolResponsibility.RESPONSIBILITY_SUPER_DIRECTOR,
        is_active=True,
    )

    state = resolve_director_operational_state(super_director, school_year=school_year)
    assert state is not None
    assert state["has_director_identity"] is False
    assert state["can_manage_students"] is False
    assert state["can_manage_assignments"] is False


# ---------------------------------------------------------------------------
# Constraint: NULL ``class_group`` is forbidden for active rows
# ---------------------------------------------------------------------------


@pytest.mark.django_db(transaction=True)
def test_cannot_create_active_assignment_without_class_group(director, course):
    group = _make_group(course)
    _join_group(director, group, OperationalGroupMembership.ROLE_DIRECTOR)
    with pytest.raises(IntegrityError):
        _assign_director(group, course, year_value=1, class_group=None, director=director)


@pytest.mark.django_db(transaction=True)
def test_class_group_only_has_one_active_director(director, course, school_year):
    other_dc = User.objects.create_user(
        username="dc_other",
        email="dc_other@escola.example",
        password="pass",
        role="director",
    )
    SchoolResponsibility.objects.create(
        user=other_dc,
        responsibility=SchoolResponsibility.RESPONSIBILITY_DIRECTOR,
        is_active=True,
    )
    group = _make_group(course)
    _join_group(director, group, OperationalGroupMembership.ROLE_DIRECTOR)
    _join_group(other_dc, group, OperationalGroupMembership.ROLE_DIRECTOR)
    class_group = _make_class_group(course, school_year)

    _assign_director(group, course, year_value=1, class_group=class_group, director=director)
    with pytest.raises(IntegrityError):
        _assign_director(group, course, year_value=1, class_group=class_group, director=other_dc)


# ---------------------------------------------------------------------------
# Migration 0089: legacy NULL rows are closed, not expanded
# ---------------------------------------------------------------------------


@pytest.mark.django_db(transaction=True)
def test_legacy_null_class_group_does_not_expand_on_migration(director, course, school_year):
    """Re-running migration 0089 closes legacy NULL rows without expanding them.

    The check directly invokes the migration's data function. To create the
    pre-migration condition (which the CheckConstraint added by the same
    migration now forbids) we temporarily drop the constraint inside the
    test's transaction — the transaction rollback restores it.
    """

    from importlib import import_module
    from django.apps import apps as django_apps
    from django.db import connection

    group = _make_group(course)
    _join_group(director, group, OperationalGroupMembership.ROLE_DIRECTOR)
    # Two ClassGroups exist for the curricular year — pre-fix code would have
    # auto-expanded into TWO new rows. We assert that does NOT happen.
    _make_class_group(course, school_year, code="1A")
    _make_class_group(course, school_year, code="1B")

    link = OperationalGroupCourse.objects.get(group=group, course=course)
    year = _ensure_curricular_year(1)

    with connection.cursor() as cursor:
        cursor.execute(
            "ALTER TABLE users_operationalgroupcoursedirectorassignment "
            "DROP CONSTRAINT IF EXISTS no_active_assignment_without_class_group"
        )
    try:
        legacy = OperationalGroupCourseDirectorAssignment.objects.create(
            group_course=link,
            curricular_year=year,
            class_group=None,
            director=director,
            status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
            is_active=True,
        )

        migration = import_module(
            "users.migrations.0089_expand_director_class_group_assignments"
        )
        migration.close_legacy_null_assignments(django_apps, None)

        legacy.refresh_from_db()
        assert legacy.is_active is False
        assert legacy.status == OperationalGroupCourseDirectorAssignment.STATUS_ENDED
        assert legacy.end_reason == "legacy_null_class_group_requires_manual_assignment"

        # Crucially: no per-class assignment was auto-created.
        expanded = OperationalGroupCourseDirectorAssignment.objects.filter(
            group_course=link,
            curricular_year=year,
            is_active=True,
            status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
            class_group__isnull=False,
        )
        assert expanded.count() == 0

        state = resolve_director_operational_state(director, school_year=school_year)
        assert state["has_course_scope"] is True  # membership still exists
        assert state["has_class_scope"] is False
        assert state["waiting_reason"] == WAITING_NO_CLASS_SCOPE
    finally:
        with connection.cursor() as cursor:
            cursor.execute(
                "ALTER TABLE users_operationalgroupcoursedirectorassignment "
                "ADD CONSTRAINT no_active_assignment_without_class_group "
                "CHECK (NOT (is_active = true AND status = 'active') "
                "OR class_group_id IS NOT NULL)"
            )


# ---------------------------------------------------------------------------
# Endpoint behaviour
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_director_without_class_scope_sees_empty_student_list(director, course, school_year):
    group = _make_group(course)
    _join_group(director, group, OperationalGroupMembership.ROLE_DIRECTOR)

    student_user = User.objects.create_user(
        username="dc_state_student",
        email="dc_state_student@escola.example",
        password="pass",
        role="student",
    )
    profile = StudentProfile.objects.create(user=student_user, course=course)
    class_group = _make_class_group(course, school_year)
    StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=school_year,
        course=course,
        class_group=class_group.code,
        class_group_ref=class_group,
        curricular_year=1,
    )

    client = APIClient()
    client.force_authenticate(director)
    response = client.get("/api/students/", HTTP_X_ACTING_CONTEXT="director")

    assert response.status_code == http_status.HTTP_200_OK
    items = response.data.get("results") or response.data.get("items") or response.data
    if isinstance(items, dict) and "results" in items:
        items = items["results"]
    assert isinstance(items, list)
    assert items == [] or len(items) == 0


@pytest.mark.django_db
def test_director_only_sees_students_of_their_class(director, course, school_year):
    group = _make_group(course)
    _join_group(director, group, OperationalGroupMembership.ROLE_DIRECTOR)
    class_a = _make_class_group(course, school_year, code="1A")
    class_b = _make_class_group(course, school_year, code="1B")
    _assign_director(group, course, year_value=1, class_group=class_a, director=director)

    def _make_student(slug, class_ref):
        user = User.objects.create_user(
            username=f"student_{slug}",
            email=f"student_{slug}@escola.example",
            password="pass",
            role="student",
        )
        profile = StudentProfile.objects.create(user=user, course=course)
        StudentEnrollment.objects.create(
            student_profile=profile,
            school_year=school_year,
            course=course,
            class_group=class_ref.code,
            class_group_ref=class_ref,
            curricular_year=1,
        )
        return user

    in_scope = _make_student("a1", class_a)
    out_of_scope = _make_student("b1", class_b)

    client = APIClient()
    client.force_authenticate(director)
    response = client.get("/api/students/", HTTP_X_ACTING_CONTEXT="director")

    assert response.status_code == http_status.HTTP_200_OK
    items = response.data.get("results") or response.data
    if isinstance(items, dict) and "results" in items:
        items = items["results"]
    emails = {item.get("email") for item in items}
    assert in_scope.email in emails
    assert out_of_scope.email not in emails


@pytest.mark.django_db
def test_me_payload_exposes_director_operational_state(director):
    client = APIClient()
    client.force_authenticate(director)
    response = client.get("/api/me/")
    assert response.status_code == http_status.HTTP_200_OK
    body = response.json()
    assert "director_operational_state" in body
    state = body["director_operational_state"]
    assert state["has_director_identity"] is True
    assert state["waiting_reason"] == WAITING_NO_COURSE_SCOPE
