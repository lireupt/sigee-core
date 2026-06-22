from typing import Optional, Set

from django.db.models import Q
from rest_framework.exceptions import ValidationError

from users.models import (
    DirectorCourse,
    OperationalGroupCourse,
    OperationalGroupCourseDirectorAssignment,
    OperationalGroupMembership,
    SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES,
    SchoolResponsibility,
    TechnicianCourse,
)
from users.utils.school_years import ActiveSchoolYearResolutionError, resolve_school_year


def _resolve_school_year_id(school_year) -> Optional[int]:
    if school_year is None or school_year == "":
        return None
    if hasattr(school_year, "id"):
        return school_year.id
    try:
        year_obj = resolve_school_year(str(school_year))
        return year_obj.id
    except (ValidationError, ActiveSchoolYearResolutionError):
        return None


def _resolve_group_scope_ids(user, *, membership_role, school_year=None) -> tuple[Set[int], bool]:
    # ``school_year`` is accepted for backwards-compatibility but no longer
    # narrows membership: coordination areas are permanent per course. Annual
    # narrowing is enforced downstream via ClassGroup / StudentEnrollment.
    del school_year
    if not user or not getattr(user, "is_authenticated", False):
        return set(), False
    qs = OperationalGroupMembership.objects.filter(
        user=user,
        role_in_group=membership_role,
        group__is_active=True,
    )
    group_ids = set(qs.values_list("group_id", flat=True))
    return group_ids, bool(group_ids)


def _get_super_director_group_ids(user, school_year=None) -> Set[int]:
    group_ids, _ = _resolve_group_scope_ids(
        user,
        membership_role=OperationalGroupMembership.ROLE_SUPERVISOR,
        school_year=school_year,
    )
    return group_ids


def _get_director_group_ids(user, school_year=None) -> Set[int]:
    group_ids, _ = _resolve_group_scope_ids(
        user,
        membership_role=OperationalGroupMembership.ROLE_DIRECTOR,
        school_year=school_year,
    )
    return group_ids


def get_super_director_group_ids(user, school_year=None) -> Set[int]:
    if getattr(user, "role", None) != "super_director":
        return set()
    return _get_super_director_group_ids(user, school_year=school_year)


def get_director_group_ids(user, school_year=None) -> Set[int]:
    if getattr(user, "role", None) != "director":
        return set()
    return _get_director_group_ids(user, school_year=school_year)


def _get_super_director_course_ids(user, school_year=None) -> Set[int]:
    # Kept for callers that still expect a concrete set (e.g. building UI
    # filters that highlight a SuperDC's coordination areas). Authorization
    # paths must use ``get_course_ids_for_context`` instead, which now
    # returns ``None`` (unrestricted) for ``super_director``.
    group_ids = _get_super_director_group_ids(user, school_year=school_year)
    if not group_ids:
        return set()
    qs = OperationalGroupCourse.objects.filter(group_id__in=group_ids)
    return set(qs.values_list("course_id", flat=True))


def _get_group_based_course_ids(user, *, membership_role, school_year=None) -> tuple[Set[int], bool]:
    group_ids, has_group_scope = _resolve_group_scope_ids(
        user,
        membership_role=membership_role,
        school_year=school_year,
    )
    if not group_ids:
        return set(), has_group_scope
    if membership_role == OperationalGroupMembership.ROLE_DIRECTOR:
        # For directors, course scope is strictly the union of
        # ``OperationalGroupCourseDirectorAssignment`` rows owned by the
        # user. Membership in a coordination area alone does not grant
        # access — the Super Director must explicitly assign the DC.
        assignment_qs = OperationalGroupCourseDirectorAssignment.objects.filter(
            director=user,
            is_active=True,
            status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
            group_course__group_id__in=group_ids,
        )
        return set(assignment_qs.values_list("group_course__course_id", flat=True)), has_group_scope
    qs = OperationalGroupCourse.objects.filter(group_id__in=group_ids)
    return set(qs.values_list("course_id", flat=True)), has_group_scope


def _get_group_based_course_scope_entries(
    user,
    *,
    membership_role,
    school_year=None,
    include_curricular_years=False,
    active_only=True,
) -> tuple[list[dict], bool]:
    group_ids, has_group_scope = _resolve_group_scope_ids(
        user,
        membership_role=membership_role,
        school_year=school_year,
    )
    if not group_ids:
        return [], has_group_scope
    if include_curricular_years and membership_role == OperationalGroupMembership.ROLE_DIRECTOR:
        # Coordination areas are permanent, but director-by-class-group
        # assignments are annual. Narrow the explicit-assignment lookup to the
        # requested school year so directors keep their legacy curricular-year
        # scope for past/future years when no explicit assignment exists yet.
        school_year_id = _resolve_school_year_id(school_year)
        assignment_qs = OperationalGroupCourseDirectorAssignment.objects.filter(
            group_course__group_id__in=group_ids,
            is_active=True,
            status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
        )
        if school_year_id is not None:
            assignment_qs = assignment_qs.filter(
                Q(class_group__school_year_id=school_year_id) | Q(class_group__isnull=True)
            )
        explicit_assignments_exist = assignment_qs.exists()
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
        if school_year_id is not None:
            assignments = assignments.filter(
                Q(class_group__school_year_id=school_year_id) | Q(class_group__isnull=True)
            )
        by_course = {}
        for assignment in assignments:
            entry = by_course.setdefault(
                assignment.group_course.course_id,
                {"curricular_years": set(), "class_group_ids": set(), "class_group_codes": set()},
            )
            entry["curricular_years"].add(assignment.curricular_year.value)
            if assignment.class_group_id:
                entry["class_group_ids"].add(assignment.class_group_id)
                entry["class_group_codes"].add(assignment.class_group.code)
            else:
                entry["class_group_ids"] = None
                entry["class_group_codes"] = None
        if by_course:
            return [
                {
                    "course_id": course_id,
                    "curricular_years": data["curricular_years"],
                    **(
                        {}
                        if data["class_group_ids"] is None
                        else {
                            "class_group_ids": data["class_group_ids"],
                            "class_group_codes": data["class_group_codes"],
                        }
                    ),
                }
                for course_id, data in sorted(by_course.items())
            ], has_group_scope
        if explicit_assignments_exist:
            # Group has director assignments but none belong to this user, or
            # the user's assignments are inactive — no scope. The legacy
            # ``DirectorCourse`` fallback was removed: scope must always be
            # expressed via OperationalGroupCourseDirectorAssignment now.
            return [], has_group_scope

        # No explicit director assignments at all → no scope. Coordination
        # areas alone (without a director assignment for this user) do not
        # grant access.
        return [], has_group_scope
    links = (
        OperationalGroupCourse.objects.filter(group_id__in=group_ids)
        .prefetch_related("curricular_years")
        .order_by("course_id")
    )
    by_course = {}
    unrestricted_course_ids = set()
    for link in links:
        course_id = link.course_id
        if not include_curricular_years:
            unrestricted_course_ids.add(course_id)
            continue
        values = set(link.curricular_years.values_list("value", flat=True))
        if not values:
            unrestricted_course_ids.add(course_id)
            by_course.pop(course_id, None)
            continue
        if course_id not in unrestricted_course_ids:
            by_course.setdefault(course_id, set()).update(values)

    entries = [
        {"course_id": course_id, "curricular_years": set()}
        for course_id in sorted(unrestricted_course_ids)
    ]
    entries.extend(
        {"course_id": course_id, "curricular_years": values}
        for course_id, values in sorted(by_course.items())
    )
    return entries, has_group_scope


def get_super_director_course_ids(user, school_year=None) -> Set[int]:
    if getattr(user, "role", None) != "super_director":
        return set()
    return _get_super_director_course_ids(user, school_year=school_year)


def get_super_director_director_user_ids(user, school_year=None) -> Set[int]:
    """Return the set of director user ids visible to a SuperDC.

    SuperDC is a platform-global responsibility, so every active director is
    in scope, regardless of which (if any) coordination areas the SuperDC
    happens to supervise.
    """
    if getattr(user, "role", None) != "super_director":
        return set()
    del school_year  # SuperDC scope is global, not narrowed by year
    qs = OperationalGroupMembership.objects.filter(
        role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
        group__is_active=True,
    )
    return set(qs.values_list("user_id", flat=True))


def _get_director_course_ids_from_legacy_responsibility(user, active_only: bool = True, school_year=None) -> Set[int]:
    director = getattr(user, "director_profile", None)
    if not director:
        return set()
    if not director.is_active:
        return set()
    # Legacy fallback during migration away from DirectorCourse.
    qs = DirectorCourse.objects.filter(director=director)
    school_year_id = _resolve_school_year_id(school_year)
    if school_year_id is not None:
        qs = qs.filter(Q(school_year_id=school_year_id) | Q(school_year__isnull=True))
    if active_only:
        qs = qs.filter(is_active=True)
    return set(qs.values_list("course_id", flat=True))


def _get_director_course_ids_from_responsibility(user, active_only: bool = True, school_year=None) -> Set[int]:
    # Director course scope is derived strictly from
    # ``OperationalGroupCourseDirectorAssignment`` rows. The legacy
    # ``DirectorCourse`` fallback was removed: an empty result means the
    # Super Director has not assigned this user to any course yet.
    del active_only  # kept for signature compatibility
    group_course_ids, _ = _get_group_based_course_ids(
        user,
        membership_role=OperationalGroupMembership.ROLE_DIRECTOR,
        school_year=school_year,
    )
    return group_course_ids


def get_group_ids_for_context(user, context, school_year=None) -> Set[int]:
    if context == SchoolResponsibility.RESPONSIBILITY_DIRECTOR:
        return _get_director_group_ids(user, school_year=school_year)
    if context == SchoolResponsibility.RESPONSIBILITY_SUPER_DIRECTOR:
        return _get_super_director_group_ids(user, school_year=school_year)
    return set()


def get_course_ids_for_context(user, context, active_only: bool = True, school_year=None) -> Optional[Set[int]]:
    """
    Returns effective course ids for an explicit acting context.
    - None means unrestricted (staff/admin/super_director).
    - Empty set means no access for the selected context.
    - No scope unioning is performed across responsibilities.

    ``super_director`` is a platform-global responsibility: a user acting as
    SuperDC has access to every course, regardless of
    ``OperationalGroupMembership`` rows. Membership rows continue to scope
    only the ``director`` acting context.
    """
    if not user or not getattr(user, "is_authenticated", False):
        return set()
    if user.is_staff:
        return None
    if context == SchoolResponsibility.RESPONSIBILITY_SUPER_DIRECTOR:
        if getattr(user, "role", None) != "super_director":
            return set()
        return None
    if context == SchoolResponsibility.RESPONSIBILITY_DIRECTOR:
        return _get_director_course_ids_from_responsibility(
            user,
            active_only=active_only,
            school_year=school_year,
        )
    return set()


def get_course_scope_entries_for_context(user, context, active_only: bool = True, school_year=None) -> Optional[list[dict]]:
    """
    Returns course scope entries for an explicit acting context.
    Empty ``curricular_years`` means unrestricted/all years of schooling for
    that course. ``None`` means unrestricted access (staff/admin and
    ``super_director`` — the latter is a platform-global responsibility and
    never narrows by operational groups).
    """
    if not user or not getattr(user, "is_authenticated", False):
        return []
    if user.is_staff:
        return None
    if context == SchoolResponsibility.RESPONSIBILITY_SUPER_DIRECTOR:
        if getattr(user, "role", None) != "super_director":
            return []
        return None
    if context == SchoolResponsibility.RESPONSIBILITY_DIRECTOR:
        director = getattr(user, "director_profile", None)
        if director and not director.is_active:
            return []
        entries, _ = _get_group_based_course_scope_entries(
            user,
            membership_role=OperationalGroupMembership.ROLE_DIRECTOR,
            school_year=school_year,
            include_curricular_years=True,
            active_only=active_only,
        )
        return entries
    return []


def filter_queryset_by_course_scope_entries(
    qs,
    scope_entries,
    *,
    course_field="course_id",
    curricular_year_field="curricular_year",
    class_group_ref_field="class_group_ref_id",
    class_group_field="class_group",
    require_class_scope=False,
):
    """Filter ``qs`` by the resolved scope entries.

    Parameters
    ----------
    require_class_scope
        When ``True`` entries that do not carry an explicit
        ``class_group_ids`` set are treated as "no scope" instead of
        "unrestricted at class level". Use this for queries that target
        per-student data — a director without an explicit class assignment
        must NOT see broad results.
    """

    if scope_entries is None:
        return qs
    if not scope_entries:
        return qs.none()

    unrestricted_course_ids = [
        entry["course_id"]
        for entry in scope_entries
        if not entry.get("curricular_years") and "class_group_ids" not in entry
    ]
    scoped_filter = Q()
    if unrestricted_course_ids and not require_class_scope:
        scoped_filter |= Q(**{f"{course_field}__in": unrestricted_course_ids})
    for entry in scope_entries:
        curricular_years = entry.get("curricular_years") or set()
        class_group_ids = entry.get("class_group_ids")
        class_group_codes = entry.get("class_group_codes")
        if require_class_scope and class_group_ids is None:
            # No explicit class assignment → no per-student access.
            continue
        if not curricular_years and class_group_ids is None:
            continue
        entry_filter = Q(**{course_field: entry["course_id"]})
        if curricular_years:
            entry_filter &= Q(**{f"{curricular_year_field}__in": sorted(curricular_years)})
        if class_group_ids is not None:
            if not class_group_ids:
                continue
            class_filter = Q(**{f"{class_group_ref_field}__in": sorted(class_group_ids)})
            if class_group_codes:
                class_filter |= Q(**{f"{class_group_field}__in": sorted(class_group_codes)})
            entry_filter &= class_filter
        scoped_filter |= entry_filter
    if not scoped_filter:
        return qs.none()
    return qs.filter(scoped_filter)


def get_director_course_ids(user, active_only: bool = True, school_year=None) -> Optional[Set[int]]:
    """
    Legacy wrapper that resolves course scope from the current singular
    ``User.role``. New request-aware flows should prefer
    ``get_course_ids_for_context(..., context=...)``.

    ``None`` means unrestricted: that includes ``user.is_staff`` and any
    user whose role is ``super_director`` (platform-global responsibility).
    """
    if not user or not getattr(user, "is_authenticated", False):
        return set()
    if user.is_staff:
        return None
    if getattr(user, "role", None) == "super_director":
        return None
    if getattr(user, "role", None) != "director":
        return set()
    return _get_director_course_ids_from_responsibility(
        user,
        active_only=active_only,
        school_year=school_year,
    )


def get_technician_course_ids(user, active_only: bool = True, school_year=None) -> Set[int]:
    if not user or not getattr(user, "is_authenticated", False):
        return set()
    if getattr(user, "role", None) != "staff_technician":
        return set()
    qs = TechnicianCourse.objects.filter(technician=user)
    school_year_id = _resolve_school_year_id(school_year)
    if school_year_id is not None:
        qs = qs.filter(Q(school_year_id=school_year_id) | Q(school_year__isnull=True))
    if active_only:
        qs = qs.filter(is_active=True)
    return set(qs.values_list("course_id", flat=True))
