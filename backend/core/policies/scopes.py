from rest_framework.exceptions import PermissionDenied

from users.models import CompanyCourse
from users.services.acting_context import SUPER_DIRECTOR_CONTEXT, get_request_acting_context
from users.services.enrollments import student_profile_in_course_scope
from users.models import StudentEnrollment
from users.utils.course_scopes import (
    filter_queryset_by_course_scope_entries,
    get_course_ids_for_context,
    get_course_scope_entries_for_context,
)

from .roles import is_admin, is_company


def _resolve_scope_context(request=None, user=None, acting_context=None):
    if acting_context is not None:
        return acting_context
    if request is not None:
        return get_request_acting_context(request, user=user)
    return None


def director_course_ids(user, active_only: bool = True, school_year=None, request=None, acting_context=None):
    resolved_context = _resolve_scope_context(request=request, user=user, acting_context=acting_context)
    if not resolved_context:
        # No acting context resolved → no scope. The legacy ``User.role``
        # fallback was removed so DC identity alone never grants access.
        return set()
    return get_course_ids_for_context(
        user,
        resolved_context,
        active_only=active_only,
        school_year=school_year,
    )


def resolve_manageable_course_ids_for_actor(user, active_only: bool = True, school_year=None, request=None, acting_context=None):
    if is_admin(user):
        return None
    resolved_context = _resolve_scope_context(request=request, user=user, acting_context=acting_context)
    if resolved_context == SUPER_DIRECTOR_CONTEXT:
        return None
    return director_course_ids(
        user,
        active_only=active_only,
        school_year=school_year,
        request=request,
        acting_context=resolved_context,
    )


def company_course_ids(user, active_only: bool = True):
    if not is_company(user):
        return set()
    profile = getattr(user, "company_profile", None)
    if not profile:
        return set()
    qs = CompanyCourse.objects.filter(company=profile)
    if active_only:
        qs = qs.filter(is_active=True)
    return set(qs.values_list("course_id", flat=True))


def can_manage_course(user, course_id: int, school_year=None, request=None, acting_context=None) -> bool:
    if is_admin(user):
        return True
    resolved_context = _resolve_scope_context(request=request, user=user, acting_context=acting_context)
    if not resolved_context:
        return False
    course_ids = director_course_ids(
        user,
        school_year=school_year,
        request=request,
        acting_context=resolved_context,
    )
    # ``None`` means unrestricted (e.g. ``super_director``); a concrete set
    # means scoped access. A truthiness check on ``course_ids`` alone would
    # incorrectly treat ``None`` as "no access".
    if course_ids is None:
        return True
    return bool(course_ids and course_id in course_ids)


def apply_director_scope(qs, user, field: str = "course_id", school_year=None, request=None, acting_context=None):
    if is_admin(user):
        return qs
    resolved_context = _resolve_scope_context(request=request, user=user, acting_context=acting_context)
    if not resolved_context:
        # Without an explicit acting context, ``User.role`` alone never grants
        # access. The previous legacy fallback let DCs with stale data slip
        # through into operational endpoints.
        return qs.none()
    course_ids = director_course_ids(
        user,
        school_year=school_year,
        request=request,
        acting_context=resolved_context,
    )
    if course_ids is None:
        # Unrestricted scope (super_director acting context) — no narrowing.
        return qs
    if not course_ids:
        return qs.none()
    return qs.filter(**{f"{field}__in": course_ids})


def filter_queryset_by_courses(qs, user, course_field: str, school_year=None, request=None, acting_context=None):
    return apply_director_scope(
        qs,
        user,
        course_field,
        school_year=school_year,
        request=request,
        acting_context=acting_context,
    )


def apply_director_scope_with_class(
    qs,
    user,
    *,
    course_field: str = "course_id",
    curricular_year_field: str = "curricular_year",
    class_group_ref_field: str = "class_group_ref_id",
    class_group_field: str = "class_group",
    school_year=None,
    request=None,
    acting_context=None,
):
    """Filter ``qs`` by the actor's effective course + class scope.

    Unlike :func:`apply_director_scope` (course-only), this helper enforces
    that DC users only see rows belonging to a ClassGroup they were
    explicitly assigned to. Super Directors keep course-wide reach because
    their scope entries do not carry ``class_group_ids``.
    """

    if is_admin(user):
        return qs
    resolved_context = _resolve_scope_context(request=request, user=user, acting_context=acting_context)
    if not resolved_context:
        return qs.none()
    scope_entries = get_course_scope_entries_for_context(
        user,
        resolved_context,
        school_year=school_year,
    )
    if scope_entries is None:
        return qs
    if not scope_entries:
        return qs.none()
    require_class_scope = resolved_context != SUPER_DIRECTOR_CONTEXT
    return filter_queryset_by_course_scope_entries(
        qs,
        scope_entries,
        course_field=course_field,
        curricular_year_field=curricular_year_field,
        class_group_ref_field=class_group_ref_field,
        class_group_field=class_group_field,
        require_class_scope=require_class_scope,
    )


def student_in_scope(student, user, school_year=None, request=None, acting_context=None) -> bool:
    if is_admin(user):
        return True
    resolved_context = _resolve_scope_context(request=request, user=user, acting_context=acting_context)
    if not resolved_context:
        return False
    scope_entries = get_course_scope_entries_for_context(
        user,
        resolved_context,
        school_year=school_year,
    )
    if scope_entries is None:
        return True
    if not scope_entries:
        return False
    profile = getattr(student, "student_profile", None)
    if not profile:
        return False
    qs = StudentEnrollment.objects.filter(student_profile=profile)
    if school_year is not None:
        qs = qs.filter(school_year__code=getattr(school_year, "code", school_year))
    return filter_queryset_by_course_scope_entries(
        qs,
        scope_entries,
        require_class_scope=(resolved_context != SUPER_DIRECTOR_CONTEXT),
    ).exists()


def require_student_in_scope(student, user, school_year=None, request=None, acting_context=None):
    if not student_in_scope(
        student,
        user,
        school_year=school_year,
        request=request,
        acting_context=acting_context,
    ):
        raise PermissionDenied("Sem permissões para este aluno.")
