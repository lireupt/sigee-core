"""Phase 1 helpers — who can read/operate an internship assignment.

These helpers exist so future phases (2+) can centralize the "tutor first,
company institutional as fallback" logic in a single place instead of
duplicating ``elif user.role == "company"`` branches across viewsets.

Current contract:
- ``assignment_operational_actor`` returns the company-side User that should
  be treated as the operational actor for a given assignment. If the
  assignment has a tutor, that tutor is the actor; otherwise it falls back
  to the institutional company user.
- ``user_can_read_assignment`` answers visibility:
  * institutional company user reads every assignment owned by their
    company;
  * tutor reads only assignments where they are the assigned tutor.
- ``user_can_operate_assignment`` answers "may this user perform an
  operational action on this assignment now". The institutional company is
  only allowed when no tutor is attached; the tutor is allowed when they
  are the assigned tutor.

They return sensible answers for legacy data: assignments with
``company_tutor=NULL`` behave like institutional-company assignments, and
residual tutor references are ignored while ``CompanyProfile.uses_tutors``
is disabled.
"""

from __future__ import annotations

from users.models import CompanyTutor
from users.services.acting_context import (
    DIRECTOR_CONTEXT,
    SUPER_DIRECTOR_CONTEXT,
    get_request_acting_context,
)
from users.utils.course_scopes import (
    filter_queryset_by_course_scope_entries,
    get_course_scope_entries_for_context,
)

from .roles import is_admin, is_authenticated, is_company, is_company_side, is_company_tutor


def _assignment_company_user(assignment):
    company = getattr(getattr(assignment, "internship", None), "company", None)
    return getattr(company, "user", None)


def _assignment_company(assignment):
    return getattr(getattr(assignment, "internship", None), "company", None)


def _has_valid_operational_tutor(assignment) -> bool:
    if assignment is None or getattr(assignment, "company_tutor_id", None) is None:
        return False
    company = _assignment_company(assignment)
    if not getattr(company, "uses_tutors", False):
        return False
    tutor = getattr(assignment, "company_tutor", None)
    if getattr(tutor, "role", None) != "company_tutor":
        return False
    try:
        profile = tutor.company_tutor
    except (AttributeError, CompanyTutor.DoesNotExist):
        return False
    return bool(profile.is_active and company is not None and profile.company_id == company.id)


def assignment_operational_actor(assignment):
    """Return the User that owns the operational responsibility for ``assignment``.

    Order:
    1. ``assignment.company_tutor`` if set.
    2. Otherwise the institutional ``CompanyProfile.user`` of the
       internship's company.
    3. ``None`` if neither is available.
    """
    if assignment is None:
        return None
    if _has_valid_operational_tutor(assignment):
        return getattr(assignment, "company_tutor", None)
    return _assignment_company_user(assignment)


def user_can_read_assignment(user, assignment) -> bool:
    """Return whether ``user`` is allowed to *read* this assignment.

    Only company-side users are answered here. The function intentionally
    does not handle students/directors/staff — those keep their existing
    code paths. For company-side users:
    - institutional account: reads every assignment of the owning company;
    - tutor: reads only assignments where they are the assigned tutor.
    """
    if not is_authenticated(user) or assignment is None:
        return False
    if is_company(user):
        company_user = _assignment_company_user(assignment)
        return company_user is not None and company_user == user
    if is_company_tutor(user):
        tutor_id = getattr(assignment, "company_tutor_id", None)
        return tutor_id is not None and tutor_id == getattr(user, "id", None)
    return False


def user_can_operate_assignment(user, assignment) -> bool:
    """Return whether ``user`` may *operate* (write) on this assignment.

    Rules:
    - institutional company account: may operate only when the assignment
      has no tutor attached. Once a tutor is set, operational actions move
      to the tutor.
    - tutor: may operate when they are the assigned tutor.
    """
    if not is_authenticated(user) or not is_company_side(user) or assignment is None:
        return False
    if is_company(user):
        company_user = _assignment_company_user(assignment)
        return (
            company_user is not None
            and company_user == user
            and not _has_valid_operational_tutor(assignment)
        )
    if is_company_tutor(user):
        return _has_valid_operational_tutor(assignment) and getattr(
            assignment,
            "company_tutor_id",
            None,
        ) == getattr(user, "id", None)
    return False


def _assignment_in_director_scope(user, assignment, *, request=None) -> bool:
    enrollment = getattr(assignment, "enrollment", None)
    school_year = getattr(enrollment, "school_year", None)
    school_year_code = getattr(school_year, "code", school_year)
    acting_context = get_request_acting_context(request, user) if request is not None else None
    if acting_context not in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}:
        return False
    scope_entries = get_course_scope_entries_for_context(
        user,
        acting_context,
        school_year=school_year_code,
    )
    if scope_entries is None:
        return True
    if not scope_entries:
        return False
    from users.models import StudentEnrollment

    qs = StudentEnrollment.objects.filter(pk=getattr(enrollment, "pk", None))
    return filter_queryset_by_course_scope_entries(
        qs,
        scope_entries,
        course_field="course_id",
        curricular_year_field="curricular_year",
        class_group_ref_field="class_group_ref_id",
        class_group_field="class_group",
    ).exists()


def can_manage_assignment_tutor(user, assignment, request=None) -> bool:
    if not is_authenticated(user) or assignment is None:
        return False
    if is_admin(user):
        return True
    if is_company(user):
        company_user = _assignment_company_user(assignment)
        return company_user is not None and company_user == user
    if is_company_tutor(user):
        return False
    return _assignment_in_director_scope(user, assignment, request=request)
