from datetime import date

import pytest

from users.models import Course, SchoolYear, StudentEnrollment, StudentProfile, User
from users.services.enrollments import backfill_missing_enrollment_from_profile, resolve_student_academic_context


@pytest.mark.django_db
def test_resolve_student_academic_context_prefers_enrollment():
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    profile_course = Course.objects.create(name="Perfil", code="PERFIL")
    enrollment_course = Course.objects.create(name="Matricula", code="MATR")
    user = User.objects.create_user(username="stud_ctx", email="stud_ctx@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(
        user=user,
        course=profile_course,
        class_group="OLD",
        ano=1,
    )
    StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=school_year,
        course=enrollment_course,
        class_group="NEW",
        curricular_year=3,
    )

    context = resolve_student_academic_context(profile, school_year)

    assert context["course"] == enrollment_course
    assert context["class_group"] == "NEW"
    assert context["curricular_year"] == 3


@pytest.mark.django_db
def test_resolve_student_academic_context_falls_back_to_profile():
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Perfil", code="PERFIL2")
    user = User.objects.create_user(username="stud_ctx_fb", email="stud_ctx_fb@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(
        user=user,
        course=course,
        class_group="12A",
        ano=2,
    )

    context = resolve_student_academic_context(profile, school_year.code)

    assert context["course"] == course
    assert context["class_group"] == "12A"
    assert context["curricular_year"] == 2


@pytest.mark.django_db
def test_backfill_missing_enrollment_from_profile_creates_current_compat_record():
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Perfil Backfill", code="PBACK")
    user = User.objects.create_user(username="stud_backfill", email="stud_backfill@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(
        user=user,
        course=course,
        class_group="11B",
        ano=3,
        school_year=school_year.code,
    )

    enrollment, created = backfill_missing_enrollment_from_profile(profile)

    assert created is True
    assert enrollment is not None
    assert enrollment.school_year == school_year
    assert enrollment.course == course
    assert enrollment.class_group == "11B"
    assert enrollment.curricular_year == 3


@pytest.mark.django_db
def test_backfill_missing_enrollment_from_profile_is_idempotent():
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Perfil Backfill 2", code="PBACK2")
    user = User.objects.create_user(username="stud_backfill2", email="stud_backfill2@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(
        user=user,
        course=course,
        class_group="10C",
        ano=1,
        school_year=school_year.code,
    )
    StudentEnrollment.objects.create(student_profile=profile, school_year=school_year, course=course)

    enrollment, created = backfill_missing_enrollment_from_profile(profile)

    assert created is False
    assert enrollment is not None
    assert StudentEnrollment.objects.filter(student_profile=profile, school_year=school_year).count() == 1
