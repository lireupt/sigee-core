from datetime import date

import pytest
from rest_framework.test import APIClient

from users.models import ClassGroup, Course, CurricularYear, SchoolYear, StudentEnrollment, StudentProfile, User


@pytest.mark.django_db
def test_curricular_year_reference_is_separate_from_school_year():
    school_year = SchoolYear.objects.create(
        code="2030/2031",
        starts_on=date(2030, 9, 1),
        ends_on=date(2031, 8, 31),
        status=SchoolYear.STATUS_PLANNED,
    )
    curricular_year, _ = CurricularYear.objects.update_or_create(
        value=2,
        defaults={"label": "2.º ano", "ordering": 2},
    )

    assert school_year.code == "2030/2031"
    assert curricular_year.value == 2
    assert str(curricular_year) == "2.º ano"


@pytest.mark.django_db
def test_existing_integer_student_enrollment_curricular_year_remains_supported():
    school_year = SchoolYear.objects.create(
        code="2031/2032",
        starts_on=date(2031, 9, 1),
        ends_on=date(2032, 8, 31),
        status=SchoolYear.STATUS_PLANNED,
    )
    course = Course.objects.create(name="Informática", code="INF")
    user = User.objects.create_user(
        username="student_curricular_year",
        email="student_curricular_year@escola.example",
        role="student",
        password="pass",
    )
    profile = StudentProfile.objects.create(user=user, course=course)

    class_group = ClassGroup.objects.create(
        school_year=school_year,
        course=course,
        curricular_year=2,
        code="2A",
    )
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=school_year,
        course=course,
        class_group_ref=class_group,
        curricular_year=2,
    )

    assert enrollment.curricular_year == 2
    assert enrollment.school_year.code == "2031/2032"
    assert enrollment.class_group_ref is not None
    # ``code`` is derived from (turma, curricular_year). Year 2 -> "11" in the
    # Portuguese secondary mapping (1->10, 2->11, 3->12).
    assert enrollment.class_group_ref.turma.code == "A"
    assert enrollment.class_group_ref.code == "11A"
    # The cached ``class_group`` string mirrors the derived class group code.
    assert enrollment.class_group == "11A"


@pytest.mark.django_db
def test_class_group_is_unique_per_school_year_course_curricular_year_and_code():
    school_year = SchoolYear.objects.create(
        code="2040/2041",
        starts_on=date(2040, 9, 1),
        ends_on=date(2041, 8, 31),
        status=SchoolYear.STATUS_PLANNED,
    )
    course = Course.objects.create(name="Informática", code="INF-CG-U")
    ClassGroup.objects.create(
        school_year=school_year,
        course=course,
        curricular_year=2,
        code="A",
        label="2.º A",
    )

    with pytest.raises(Exception):
        ClassGroup.objects.create(
            school_year=school_year,
            course=course,
            curricular_year=2,
            code="A",
            label="2.º A duplicada",
        )


@pytest.mark.django_db
def test_curricular_year_options_only_expose_professional_course_years():
    CurricularYear.objects.update_or_create(value=1, defaults={"label": "1.º ano", "ordering": 1, "is_active": True})
    CurricularYear.objects.update_or_create(value=2, defaults={"label": "2.º ano", "ordering": 2, "is_active": True})
    CurricularYear.objects.update_or_create(value=3, defaults={"label": "3.º ano", "ordering": 3, "is_active": True})
    CurricularYear.objects.update_or_create(value=4, defaults={"label": "4.º ano", "ordering": 4, "is_active": True})
    CurricularYear.objects.update_or_create(value=9, defaults={"label": "9.º ano", "ordering": 9, "is_active": False})
    user = User.objects.create_user(username="curricular_year_options", email="cy-options@escola.example", password="pass", role="super_director")

    client = APIClient()
    client.force_authenticate(user)
    resp = client.get("/api/curricular-years/")

    assert resp.status_code == 200
    assert [item["value"] for item in resp.data] == [1, 2, 3]
