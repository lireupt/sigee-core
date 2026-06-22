from __future__ import annotations

from django.db.models import Q

from users.models import (
    DirectorCourse,
    OperationalGroupCourse,
    OperationalGroupCourseDirectorAssignment,
    OperationalGroupMembership,
    SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES,
    SchoolResponsibility,
)
from users.services.director_state import resolve_director_operational_state
from users.services.school_responsibilities import get_effective_school_responsibilities
from users.utils.school_years import ActiveSchoolYearResolutionError, get_active_school_year


RESPONSIBILITY_LABELS = {
    SchoolResponsibility.RESPONSIBILITY_DIRECTOR: "Diretor de Curso",
    SchoolResponsibility.RESPONSIBILITY_SUPER_DIRECTOR: "Super Diretor",
}

DEFAULT_CONTEXT_ROUTES = {
    SchoolResponsibility.RESPONSIBILITY_DIRECTOR: "/director/dashboard",
    SchoolResponsibility.RESPONSIBILITY_SUPER_DIRECTOR: "/super-director/dashboard",
}


def _identity_type(user) -> str:
    role = getattr(user, "role", None)
    if role == "company":
        return "company"
    if role == "student":
        return "student"
    if role == "platform_admin":
        return "platform_admin"
    if role in {"director", "super_director", "staff_technician"}:
        return "school_staff"
    return "unknown"


def _legacy_school_responsibilities(user) -> set[str]:
    role = getattr(user, "role", None)
    if role == "course_director":
        return {SchoolResponsibility.RESPONSIBILITY_DIRECTOR}
    if role in {
        SchoolResponsibility.RESPONSIBILITY_DIRECTOR,
        SchoolResponsibility.RESPONSIBILITY_SUPER_DIRECTOR,
    }:
        return {role}
    return set()


def resolve_available_school_responsibilities(user) -> list[dict]:
    responsibility_codes = get_effective_school_responsibilities(user) | _legacy_school_responsibilities(user)
    school_year = None
    try:
        school_year = get_active_school_year()
    except ActiveSchoolYearResolutionError:
        school_year = None

    items = []
    for code in sorted(responsibility_codes):
        course_ids = _context_course_ids(user, code, school_year.code if school_year else None)
        items.append(
            {
                "code": code,
                "label": RESPONSIBILITY_LABELS.get(code, code),
                "has_scope": bool(course_ids),
            }
        )
    return items


def resolve_allowed_contexts(user) -> list[dict]:
    items = []
    for responsibility in resolve_available_school_responsibilities(user):
        code = responsibility["code"]
        items.append(
            {
                "code": code,
                "label": responsibility["label"],
                "default_route": DEFAULT_CONTEXT_ROUTES.get(code, ""),
            }
        )
    return items


def resolve_preferred_staff_context(user) -> str | None:
    preferred_context = (getattr(user, "preferred_staff_context", None) or "").strip().lower()
    if not preferred_context:
        return None

    allowed_context_codes = {
        item["code"]
        for item in resolve_allowed_contexts(user)
        if item.get("code")
    }
    if preferred_context in allowed_context_codes:
        return preferred_context
    return None


def resolve_active_context(user) -> dict | None:
    role = getattr(user, "role", None)
    if role == "course_director":
        role = SchoolResponsibility.RESPONSIBILITY_DIRECTOR

    preferred_context = resolve_preferred_staff_context(user)
    if preferred_context:
        return {
            "code": preferred_context,
            "label": RESPONSIBILITY_LABELS.get(preferred_context, preferred_context),
            "source": "preferred_staff_context",
        }

    if role not in {
        SchoolResponsibility.RESPONSIBILITY_DIRECTOR,
        SchoolResponsibility.RESPONSIBILITY_SUPER_DIRECTOR,
    }:
        return None
    return {
        "code": role,
        "label": RESPONSIBILITY_LABELS.get(role, role),
        "source": "legacy_role",
    }


def _context_course_ids(user, context_code: str, school_year_code=None) -> list[int]:
    if context_code == SchoolResponsibility.RESPONSIBILITY_DIRECTOR:
        group_ids = _context_group_ids(user, context_code, school_year_code)
        if group_ids:
            explicit_assignments_exist = OperationalGroupCourseDirectorAssignment.objects.filter(
                group_course__group_id__in=group_ids,
                is_active=True,
            ).exists()
            assignment_course_ids = set(
                OperationalGroupCourseDirectorAssignment.objects.filter(
                    director=user,
                    is_active=True,
                    group_course__group_id__in=group_ids,
                ).values_list("group_course__course_id", flat=True)
            )
            if explicit_assignments_exist:
                return sorted(assignment_course_ids)
            return sorted(
                set(OperationalGroupCourse.objects.filter(group_id__in=group_ids).values_list("course_id", flat=True))
            )
        # Legacy fallback while director-side runtime compatibility still
        # exists for users without operational-group annual scope.
        qs = DirectorCourse.objects.filter(director__user=user, is_active=True)
        if school_year_code:
            qs = qs.filter(Q(school_year__code=school_year_code) | Q(school_year__isnull=True))
        return sorted(set(qs.values_list("course_id", flat=True)))
    if context_code == SchoolResponsibility.RESPONSIBILITY_SUPER_DIRECTOR:
        group_ids = _context_group_ids(user, context_code, school_year_code)
        if not group_ids:
            return []
        return sorted(
            set(OperationalGroupCourse.objects.filter(group_id__in=group_ids).values_list("course_id", flat=True))
        )
    return []


def _context_course_scopes(user, context_code: str, school_year_code=None) -> list[dict]:
    course_ids = _context_course_ids(user, context_code, school_year_code)
    group_ids = _context_group_ids(user, context_code, school_year_code)
    if not group_ids:
        return [{"course_id": course_id, "curricular_years": []} for course_id in course_ids]

    if context_code == SchoolResponsibility.RESPONSIBILITY_DIRECTOR:
        explicit_assignments_exist = OperationalGroupCourseDirectorAssignment.objects.filter(
            group_course__group_id__in=group_ids,
            is_active=True,
            status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
        ).exists()
        assignments = (
            OperationalGroupCourseDirectorAssignment.objects.filter(
                director=user,
                is_active=True,
                status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
                group_course__group_id__in=group_ids,
                curricular_year__is_active=True,
                curricular_year__value__in=SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES,
            )
            .select_related("group_course", "curricular_year", "class_group")
            .order_by("group_course__course_id", "curricular_year__value", "class_group__code")
        )
        scopes = {}
        for assignment in assignments:
            scope = scopes.setdefault(
                assignment.group_course.course_id,
                {"curricular_years": set(), "class_groups": []},
            )
            scope["curricular_years"].add(assignment.curricular_year.value)
            if assignment.class_group_id:
                scope["class_groups"].append(
                    {
                        "id": assignment.class_group_id,
                        "code": assignment.class_group.code,
                        "label": assignment.class_group.label,
                        "curricular_year": assignment.curricular_year.value,
                    }
                )
        if scopes:
            return [
                {
                    "course_id": course_id,
                    "curricular_years": sorted(values["curricular_years"]),
                    "class_groups": sorted(values["class_groups"], key=lambda item: (item["curricular_year"], item["code"])),
                }
                for course_id, values in sorted(scopes.items())
            ]
        if explicit_assignments_exist:
            return []

    links = (
        OperationalGroupCourse.objects.filter(group_id__in=group_ids)
        .prefetch_related("curricular_years")
        .order_by("course_id")
    )
    scopes = {}
    unrestricted = set()
    include_curricular_years = context_code == SchoolResponsibility.RESPONSIBILITY_DIRECTOR
    for link in links:
        if not include_curricular_years:
            unrestricted.add(link.course_id)
            continue
        values = set(link.curricular_years.values_list("value", flat=True))
        if not values:
            unrestricted.add(link.course_id)
            scopes.pop(link.course_id, None)
            continue
        if link.course_id not in unrestricted:
            scopes.setdefault(link.course_id, set()).update(values)

    items = [{"course_id": course_id, "curricular_years": []} for course_id in sorted(unrestricted)]
    items.extend(
        {"course_id": course_id, "curricular_years": sorted(values)}
        for course_id, values in sorted(scopes.items())
    )
    return items


def _context_group_ids(user, context_code: str, school_year_code=None) -> list[int]:
    # ``school_year_code`` retained for callsite compatibility; coordination
    # areas are permanent per course, so we no longer narrow membership by year.
    del school_year_code
    if context_code == SchoolResponsibility.RESPONSIBILITY_DIRECTOR:
        qs = OperationalGroupMembership.objects.filter(
            user=user,
            role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
            group__is_active=True,
        )
        return sorted(set(qs.values_list("group_id", flat=True)))
    if context_code == SchoolResponsibility.RESPONSIBILITY_SUPER_DIRECTOR:
        qs = OperationalGroupMembership.objects.filter(
            user=user,
            role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
            group__is_active=True,
        )
        return sorted(set(qs.values_list("group_id", flat=True)))
    return []


def resolve_context_scope_summary(user, active_context: dict | None) -> dict | None:
    if not active_context:
        return None

    school_year = None
    try:
        school_year = get_active_school_year()
    except ActiveSchoolYearResolutionError:
        school_year = None

    school_year_code = school_year.code if school_year else ""
    code = active_context.get("code") or ""
    course_ids = _context_course_ids(user, code, school_year_code or None)
    course_scopes = _context_course_scopes(user, code, school_year_code or None)
    group_ids = _context_group_ids(user, code, school_year_code or None)

    return {
        "school_year": school_year_code,
        "course_ids": course_ids,
        "course_scopes": course_scopes,
        "group_ids": group_ids,
        "has_scope": bool(course_ids),
    }


def build_me_identity_metadata(user) -> dict:
    active_context = resolve_active_context(user)
    return {
        "identity_type": _identity_type(user),
        "available_responsibilities": resolve_available_school_responsibilities(user),
        "allowed_contexts": resolve_allowed_contexts(user),
        "preferred_staff_context": resolve_preferred_staff_context(user),
        "active_context": active_context,
        "context_scope_summary": resolve_context_scope_summary(user, active_context),
        "director_operational_state": resolve_director_operational_state(user),
    }
