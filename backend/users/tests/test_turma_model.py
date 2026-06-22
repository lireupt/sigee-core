import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from users.models import ClassGroup, Course, CurricularYear, SchoolYear, Turma


def _ensure_curricular_year(value=2):
    year, _ = CurricularYear.objects.update_or_create(
        value=value,
        defaults={"label": f"{value}.º ano", "ordering": value, "is_active": True},
    )
    return year


def _ensure_school_year(code="2025/2026", status_value=SchoolYear.STATUS_ACTIVE):
    obj, _ = SchoolYear.objects.get_or_create(
        code=code,
        defaults={
            "starts_on": "2025-09-01",
            "ends_on": "2026-07-31",
            "status": status_value,
        },
    )
    return obj


@pytest.mark.django_db
def test_turma_requires_unique_course_code():
    course = Course.objects.create(name="Informática", code="INF")
    Turma.objects.create(course=course, code="A")
    with pytest.raises((IntegrityError, ValidationError)):
        with transaction.atomic():
            Turma.objects.create(course=course, code="A")


@pytest.mark.django_db
def test_same_turma_code_allowed_for_different_courses():
    informatica = Course.objects.create(name="Informática", code="INF")
    multimedia = Course.objects.create(name="Multimédia", code="MM")
    Turma.objects.create(course=informatica, code="A")
    Turma.objects.create(course=multimedia, code="A")
    assert Turma.objects.filter(code="A").count() == 2


@pytest.mark.django_db
def test_class_group_auto_resolves_turma_from_course_and_code():
    _ensure_curricular_year(2)
    school_year = _ensure_school_year()
    course = Course.objects.create(name="Informática", code="INF")
    cg = ClassGroup.objects.create(
        school_year=school_year,
        course=course,
        curricular_year=2,
        code="A",
    )
    assert cg.turma_id is not None
    assert cg.turma.course_id == course.id
    assert cg.turma.code == "A"


@pytest.mark.django_db
def test_class_group_reuses_existing_turma_when_course_and_code_match():
    _ensure_curricular_year(1)
    _ensure_curricular_year(2)
    school_year_a = _ensure_school_year("2024/2025", SchoolYear.STATUS_CLOSED)
    school_year_b = _ensure_school_year("2025/2026", SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="Informática", code="INF")
    cg_first = ClassGroup.objects.create(
        school_year=school_year_a,
        course=course,
        curricular_year=1,
        code="A",
    )
    cg_second = ClassGroup.objects.create(
        school_year=school_year_b,
        course=course,
        curricular_year=2,
        code="A",
    )
    assert cg_first.turma_id == cg_second.turma_id
    assert Turma.objects.filter(course=course, code="A").count() == 1


@pytest.mark.django_db
def test_class_group_rejects_turma_from_different_course():
    _ensure_curricular_year(2)
    school_year = _ensure_school_year()
    informatica = Course.objects.create(name="Informática", code="INF")
    multimedia = Course.objects.create(name="Multimédia", code="MM")
    other_course_turma = Turma.objects.create(course=multimedia, code="A")
    with pytest.raises(ValidationError) as excinfo:
        ClassGroup.objects.create(
            school_year=school_year,
            course=informatica,
            turma=other_course_turma,
            curricular_year=2,
            code="A",
        )
    assert "turma" in excinfo.value.message_dict


@pytest.mark.django_db
def test_class_group_rejects_two_placements_for_same_turma_in_same_school_year():
    _ensure_curricular_year(1)
    _ensure_curricular_year(2)
    school_year = _ensure_school_year()
    course = Course.objects.create(name="Informática", code="INF")
    ClassGroup.objects.create(
        school_year=school_year,
        course=course,
        curricular_year=1,
        code="A",
    )
    # Reuses the same Turma (same course + code) in the same school year.
    with pytest.raises((IntegrityError, ValidationError)):
        with transaction.atomic():
            ClassGroup.objects.create(
                school_year=school_year,
                course=course,
                curricular_year=2,
                code="A",
            )


@pytest.mark.django_db
def test_same_turma_can_be_placed_in_different_school_years():
    _ensure_curricular_year(1)
    _ensure_curricular_year(2)
    sy_a = _ensure_school_year("2024/2025", SchoolYear.STATUS_CLOSED)
    sy_b = _ensure_school_year("2025/2026", SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="Informática", code="INF")
    cg_a = ClassGroup.objects.create(school_year=sy_a, course=course, curricular_year=1, code="A")
    cg_b = ClassGroup.objects.create(school_year=sy_b, course=course, curricular_year=2, code="A")
    assert cg_a.turma_id == cg_b.turma_id
    assert {sy.school_year_id for sy in [cg_a, cg_b]} == {sy_a.id, sy_b.id}


@pytest.mark.django_db
def test_same_code_for_different_courses_creates_independent_class_groups():
    _ensure_curricular_year(2)
    sy = _ensure_school_year()
    informatica = Course.objects.create(name="Informática", code="INF")
    multimedia = Course.objects.create(name="Multimédia", code="MM")
    cg_inf = ClassGroup.objects.create(school_year=sy, course=informatica, curricular_year=2, code="A")
    cg_mm = ClassGroup.objects.create(school_year=sy, course=multimedia, curricular_year=2, code="A")
    assert cg_inf.turma_id != cg_mm.turma_id
    assert cg_inf.turma.course_id == informatica.id
    assert cg_mm.turma.course_id == multimedia.id
