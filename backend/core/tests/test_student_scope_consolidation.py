from datetime import date

import pytest

from core.policies.scopes import student_in_scope
from users.models import (
    Course,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    User,
)


def _link_super_director(super_director, school_year, courses):
    group = OperationalGroup.objects.create(name=f"Grupo {school_year.code}", is_active=True)
    OperationalGroupMembership.objects.create(
        group=group,
        user=super_director,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    for course in courses:
        OperationalGroupCourse.objects.create(group=group, course=course)


@pytest.mark.django_db
def test_student_in_scope_prefers_enrollment_for_requested_school_year():
    year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course_scoped = Course.objects.create(name="Scoped", code="SCOPED")
    course_profile = Course.objects.create(name="Legacy", code="LEGACY")
    super_director = User.objects.create_user(
        username="sup_scope_ctx",
        email="sup_scope_ctx@escola.example",
        role="super_director",
        password="pass",
    )
    _link_super_director(super_director, year, [course_scoped])
    student = User.objects.create_user(username="stu_scope_ctx", email="stu_scope_ctx@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, course=course_profile, curso=course_profile.name)
    StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=year,
        course=course_scoped,
        class_group="A",
        curricular_year=1,
    )

    assert student_in_scope(student, super_director, school_year=year.code, acting_context="super_director") is True


@pytest.mark.skip(
    reason=(
        "Obsolete: profile-only fallback removed. Scope now requires an "
        "explicit StudentEnrollment for the requested school_year."
    )
)
@pytest.mark.django_db
def test_student_in_scope_falls_back_to_profile_when_enrollment_missing():
    year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Scoped FB", code="SCOPEDFB")
    super_director = User.objects.create_user(
        username="sup_scope_fb",
        email="sup_scope_fb@escola.example",
        role="super_director",
        password="pass",
    )
    _link_super_director(super_director, year, [course])
    student = User.objects.create_user(username="stu_scope_fb", email="stu_scope_fb@escola.example", role="student", password="pass")
    StudentProfile.objects.create(user=student, course=course, curso=course.name, school_year=year.code)

    assert student_in_scope(student, super_director, school_year=year.code) is True


@pytest.mark.django_db
def test_student_in_scope_profile_fallback_does_not_widen_access_when_profile_year_mismatches():
    year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Scoped FB", code="SCOPEDFB2")
    super_director = User.objects.create_user(
        username="sup_scope_fb2",
        email="sup_scope_fb2@escola.example",
        role="super_director",
        password="pass",
    )
    _link_super_director(super_director, year, [course])
    student = User.objects.create_user(username="stu_scope_fb2", email="stu_scope_fb2@escola.example", role="student", password="pass")
    StudentProfile.objects.create(user=student, course=course, curso=course.name, school_year="2024/2025")

    assert student_in_scope(student, super_director, school_year=year.code) is False
