"""Test helpers that mirror the production setup for Director (DC) scope.

After the migration to ``OperationalGroupCourseDirectorAssignment``, the
legacy ``DirectorCourse`` rows are kept only for backwards compatibility
in the database — but the live scope resolution path now relies strictly
on the new model (group membership + per-class assignment).

These helpers consolidate the boilerplate needed to put a director user
into operational scope for a course/class. Use them from tests instead of
the legacy ``DirectorCourse.objects.create(...)`` pattern, which no longer
produces working scope on its own.
"""

from __future__ import annotations

from datetime import date
from typing import Iterable, Optional

from users.models import (
    ClassGroup,
    CurricularYear,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupCourseDirectorAssignment,
    OperationalGroupMembership,
    SchoolYear,
    Turma,
)


def _strip_year_prefix(code: str, curricular_year: int) -> str:
    code = (code or "").strip()
    if not code or not curricular_year:
        return code
    candidates = [str(curricular_year)]
    if 1 <= curricular_year <= 3:
        candidates.append(str(curricular_year + 9))
    for prefix in candidates:
        if (
            code.startswith(prefix)
            and len(code) > len(prefix)
            and not code[len(prefix)].isdigit()
        ):
            return code[len(prefix):].lstrip(".-_ ")
    return code


def ensure_school_year(
    code: str = "2025/2026",
    *,
    status: str = SchoolYear.STATUS_ACTIVE,
    starts_on=None,
    ends_on=None,
) -> SchoolYear:
    """Return the ``SchoolYear`` with ``code``, creating it on demand."""

    defaults = {
        "starts_on": starts_on or date(2025, 9, 1),
        "ends_on": ends_on or date(2026, 7, 31),
        "status": status,
    }
    obj, _ = SchoolYear.objects.get_or_create(code=code, defaults=defaults)
    return obj


def ensure_curricular_year(value: int = 2) -> CurricularYear:
    obj, _ = CurricularYear.objects.update_or_create(
        value=value,
        defaults={
            "label": f"{value}.º ano",
            "ordering": value,
            "is_active": True,
        },
    )
    return obj


def ensure_class_group(
    course,
    *,
    school_year: Optional[SchoolYear] = None,
    curricular_year: int = 2,
    code: str = "2A",
) -> ClassGroup:
    """Return (or create) a ClassGroup for the (school_year, turma) pair.

    The legacy ``code`` argument may include a curricular-year prefix
    (e.g. ``"2A"`` or ``"12INFA"``); strip it before resolving the
    permanent ``Turma`` so the base identity stays clean ("A" / "INFA").
    """
    school_year = school_year or ensure_school_year()
    base_code = _strip_year_prefix(code, curricular_year)
    turma, _ = Turma.objects.get_or_create(
        course=course,
        code=base_code,
        defaults={"label": base_code, "is_active": True},
    )
    cg, _ = ClassGroup.objects.get_or_create(
        school_year=school_year,
        turma=turma,
        defaults={
            "course": course,
            "curricular_year": curricular_year,
            "is_active": True,
        },
    )
    return cg


def ensure_operational_group(
    name: str,
    *,
    courses: Iterable = (),
    director=None,
    super_director=None,
) -> OperationalGroup:
    group, _ = OperationalGroup.objects.get_or_create(
        name=name,
        defaults={"is_active": True},
    )
    if super_director is not None:
        OperationalGroupMembership.objects.get_or_create(
            group=group,
            user=super_director,
            role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
        )
    if director is not None:
        OperationalGroupMembership.objects.get_or_create(
            group=group,
            user=director,
            role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
        )
    for course in courses:
        OperationalGroupCourse.objects.get_or_create(group=group, course=course)
    return group


def assign_director_to_course(
    director,
    course,
    *,
    school_year: Optional[SchoolYear] = None,
    curricular_year: int = 2,
    class_group: Optional[ClassGroup] = None,
    class_group_code: str = "2A",
    group_name: Optional[str] = None,
) -> OperationalGroupCourseDirectorAssignment:
    """Bring ``director`` into operational scope for ``course``.

    Creates everything needed for the new strict scope path to resolve:
    OperationalGroup + membership + OperationalGroupCourse + CurricularYear
    + ClassGroup + OperationalGroupCourseDirectorAssignment.

    The active CheckConstraint requires ``class_group`` to be non-null, so
    we always materialise one.
    """

    school_year = school_year or ensure_school_year()
    curricular = ensure_curricular_year(curricular_year)
    if class_group is None:
        class_group = ensure_class_group(
            course,
            school_year=school_year,
            curricular_year=curricular_year,
            code=class_group_code,
        )

    group_name = group_name or f"Grupo {getattr(course, 'code', course.id)}"
    group = ensure_operational_group(
        group_name,
        courses=[course],
        director=director,
    )
    group_course, _ = OperationalGroupCourse.objects.get_or_create(
        group=group, course=course
    )

    assignment, _ = OperationalGroupCourseDirectorAssignment.objects.get_or_create(
        group_course=group_course,
        curricular_year=curricular,
        class_group=class_group,
        director=director,
        defaults={
            "status": OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
            "is_active": True,
        },
    )
    return assignment


def assign_super_director_to_course(
    super_director,
    course,
    *,
    group_name: Optional[str] = None,
) -> OperationalGroup:
    """Place ``super_director`` over ``course`` via a supervised OperationalGroup."""

    group_name = group_name or f"Grupo Super {getattr(course, 'code', course.id)}"
    return ensure_operational_group(
        group_name,
        courses=[course],
        super_director=super_director,
    )
