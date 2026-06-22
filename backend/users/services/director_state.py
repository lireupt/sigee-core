"""Operational state resolution for the "Diretor de Curso" (DC) acting context.

Separates three distinct concerns that were previously collapsed into a single
``has_scope`` boolean:

1. **Director identity** — does the user hold the "director" responsibility at
   all (via explicit ``SchoolResponsibility``, legacy ``User.role`` or
   inferred evidence)?
2. **Course scope** — is the director assigned to at least one Course via
   ``OperationalGroupCourseDirectorAssignment``?
3. **Class scope** — does the director have at least one
   ``OperationalGroupCourseDirectorAssignment`` with a non-null ``class_group``
   in the active school year?

The resolved payload is exposed via ``/api/me/`` so the frontend can show the
right "waiting" message and the backend permission classes can gate operational
actions consistently.
"""

from __future__ import annotations

from users.models import (
    OperationalGroupCourse,
    OperationalGroupCourseDirectorAssignment,
    OperationalGroupMembership,
    SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES,
    SchoolResponsibility,
)
from users.services.school_responsibilities import (
    get_effective_school_responsibilities,
)
from users.utils.school_years import (
    ActiveSchoolYearResolutionError,
    get_active_school_year,
    resolve_school_year,
)


WAITING_NO_COURSE_SCOPE = "no_course_scope"
WAITING_NO_CLASS_SCOPE = "no_class_scope"
WAITING_DIRECTOR_INACTIVE = "director_inactive"


def _has_director_identity(user) -> bool:
    effective = get_effective_school_responsibilities(user)
    if SchoolResponsibility.RESPONSIBILITY_DIRECTOR in effective:
        return True
    role = getattr(user, "role", None)
    return role in {"director", "course_director"}


def _resolve_school_year(school_year):
    if school_year is None:
        try:
            return get_active_school_year()
        except ActiveSchoolYearResolutionError:
            return None
    if hasattr(school_year, "code"):
        return school_year
    try:
        return resolve_school_year(str(school_year))
    except Exception:  # pragma: no cover - defensive
        return None


def _empty_state(*, has_identity: bool, waiting_reason: str | None) -> dict:
    return {
        "has_director_identity": has_identity,
        "has_course_scope": False,
        "has_class_scope": False,
        "assigned_courses": [],
        "assigned_class_groups": [],
        "can_manage_students": False,
        "can_manage_assignments": False,
        "can_manage_daily_logs": False,
        "can_manage_companies": has_identity,
        "waiting_reason": waiting_reason,
    }


def _resolve_course_scope_from_membership(user) -> dict[int, dict]:
    """Return courses associated to the user via DC group membership.

    A DC is associated to a course as soon as the Super Director places them
    in an ``OperationalGroup`` that covers that course — even before any
    per-class assignment exists. ``has_course_scope`` is therefore decoupled
    from active per-class assignments, so a DC awaiting class attribution
    surfaces with ``waiting_reason="no_class_scope"`` instead of
    ``no_course_scope``.
    """

    group_course_rows = (
        OperationalGroupCourse.objects.filter(
            group__memberships__user=user,
            group__memberships__role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
            group__is_active=True,
        )
        .select_related("course")
        .distinct()
    )
    courses: dict[int, dict] = {}
    for row in group_course_rows:
        course = row.course
        if course.id in courses:
            continue
        courses[course.id] = {
            "id": course.id,
            "code": (getattr(course, "code", "") or ""),
            "name": getattr(course, "name", "") or str(course),
        }
    return courses


def resolve_director_operational_state(user, *, school_year=None) -> dict | None:
    """Return the director's operational state, or ``None`` if not authenticated.

    The returned dict ALWAYS exposes ``has_director_identity``; callers may
    therefore reliably read it from ``/api/me/`` regardless of the user's
    active context.
    """

    if not user or not getattr(user, "is_authenticated", False):
        return None

    has_identity = _has_director_identity(user)
    if not has_identity:
        return _empty_state(has_identity=False, waiting_reason=None)

    director_profile = getattr(user, "director_profile", None)
    if director_profile is not None and not director_profile.is_active:
        return _empty_state(has_identity=True, waiting_reason=WAITING_DIRECTOR_INACTIVE)

    year_obj = _resolve_school_year(school_year)

    # ``has_course_scope`` is derived from group membership, not from active
    # per-class assignments. A DC kept in the coordination area but pending
    # turma attribution must still see "course assigned, awaiting class".
    assigned_courses = _resolve_course_scope_from_membership(user)

    assignments = (
        OperationalGroupCourseDirectorAssignment.objects.filter(
            director=user,
            is_active=True,
            status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
            class_group__isnull=False,
            curricular_year__is_active=True,
            curricular_year__value__in=SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES,
        )
        .select_related("group_course__course", "curricular_year", "class_group")
    )

    if year_obj is not None:
        assignments = assignments.filter(class_group__school_year=year_obj)

    assigned_class_groups: list[dict] = []
    seen_class_group_ids: set[int] = set()

    for assignment in assignments:
        course = assignment.group_course.course
        course_id = assignment.group_course.course_id
        # A DC may end up with a per-class assignment for a course that
        # somehow lost its group link (data drift). Surface that course too
        # so the class is not hidden from the operational view.
        assigned_courses.setdefault(
            course_id,
            {
                "id": course.id,
                "code": (getattr(course, "code", "") or ""),
                "name": getattr(course, "name", "") or str(course),
            },
        )
        if assignment.class_group_id in seen_class_group_ids:
            continue
        seen_class_group_ids.add(assignment.class_group_id)
        class_group = assignment.class_group
        assigned_class_groups.append(
            {
                "id": class_group.id,
                "code": class_group.code,
                "label": class_group.label or class_group.code,
                "course_id": course_id,
                "curricular_year": assignment.curricular_year.value,
            }
        )

    has_course_scope = bool(assigned_courses)
    has_class_scope = bool(assigned_class_groups)

    if not has_course_scope:
        waiting_reason = WAITING_NO_COURSE_SCOPE
    elif not has_class_scope:
        waiting_reason = WAITING_NO_CLASS_SCOPE
    else:
        waiting_reason = None

    can_operate = has_course_scope and has_class_scope

    return {
        "has_director_identity": True,
        "has_course_scope": has_course_scope,
        "has_class_scope": has_class_scope,
        "assigned_courses": sorted(assigned_courses.values(), key=lambda item: item["name"]),
        "assigned_class_groups": sorted(
            assigned_class_groups,
            key=lambda item: (item["course_id"], item["curricular_year"], item["code"]),
        ),
        "can_manage_students": can_operate,
        "can_manage_assignments": can_operate,
        "can_manage_daily_logs": can_operate,
        "can_manage_companies": True,
        "waiting_reason": waiting_reason,
    }


def get_director_class_group_ids(user, *, school_year=None) -> set[int]:
    """Return the ClassGroup ids the director may operate in.

    Empty set means "no class-scope assigned" — endpoints should treat this as
    "show nothing" rather than "show everything".
    """

    state = resolve_director_operational_state(user, school_year=school_year)
    if not state or not state.get("has_class_scope"):
        return set()
    return {item["id"] for item in state.get("assigned_class_groups", [])}


def director_can_manage_students(user, *, school_year=None) -> bool:
    state = resolve_director_operational_state(user, school_year=school_year)
    return bool(state and state.get("can_manage_students"))


def director_can_manage_assignments(user, *, school_year=None) -> bool:
    state = resolve_director_operational_state(user, school_year=school_year)
    return bool(state and state.get("can_manage_assignments"))


def director_can_manage_daily_logs(user, *, school_year=None) -> bool:
    state = resolve_director_operational_state(user, school_year=school_year)
    return bool(state and state.get("can_manage_daily_logs"))
