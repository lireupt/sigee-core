from rest_framework.permissions import BasePermission, SAFE_METHODS

from users.models import CompanyTutor
from users.services.acting_context import DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT, get_request_acting_context
from users.services.director_state import resolve_director_operational_state


class IsDirectorOrAdmin(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if user.is_staff:
            return True
        return get_request_acting_context(request, user) in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}


class _DirectorCapabilityPermission(BasePermission):
    """Base class for DC-operational permissions.

    Subclasses set ``capability_flag`` to one of the booleans in
    ``director_operational_state``. Admins and Super Directors bypass the
    check; other roles fall back to the legacy DC gate.
    """

    capability_flag: str = ""

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if user.is_staff:
            return True
        acting_context = get_request_acting_context(request, user)
        if acting_context == SUPER_DIRECTOR_CONTEXT:
            return True
        if acting_context != DIRECTOR_CONTEXT:
            return False
        state = resolve_director_operational_state(user)
        return bool(state and state.get(self.capability_flag))


class CanManageStudents(_DirectorCapabilityPermission):
    """Gate operational actions on students: requires course + class scope."""

    capability_flag = "can_manage_students"


class CanManageAssignments(_DirectorCapabilityPermission):
    """Gate proposals, internship assignments and year-transition flows."""

    capability_flag = "can_manage_assignments"


class CanManageDailyLogs(_DirectorCapabilityPermission):
    """Gate daily-log review and validation actions."""

    capability_flag = "can_manage_daily_logs"


class IsCompanyUser(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.role == "company")


class IsCompanyTutorUser(BasePermission):
    """Phase 3 — gates the read-only tutor namespace."""

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.role == "company_tutor")


class IsAssignmentTutor(BasePermission):
    """Object-level: the tutor must be the assigned tutor of this assignment."""

    def has_object_permission(self, request, view, obj):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        tutor_id = getattr(obj, "company_tutor_id", None)
        return tutor_id is not None and tutor_id == user.id and assignment_has_operational_tutor(obj)


def _assignment_for_review_target(obj):
    """Resolve the underlying ``InternshipAssignment`` for review-target objects.

    Handles both ``InternshipDailyLogEntry`` (which exposes ``assignment``)
    and ``InternshipExpectedDayException`` (which exposes the assignment
    via ``expected_day.assignment``).
    """
    direct = getattr(obj, "assignment", None)
    if direct is not None:
        return direct
    expected_day = getattr(obj, "expected_day", None)
    return getattr(expected_day, "assignment", None) if expected_day else None


class IsReviewTargetAssignmentTutor(BasePermission):
    """Object-level: the user is the tutor of the assignment the target belongs to.

    Phase 4 uses this for daily-log entries and expected-day exceptions —
    objects that are not themselves assignments but live under one. The
    queryset is already scoped per-tutor, but this layer is a second wall:
    if a crafted id leaks through, the answer is still 403.
    """

    def has_object_permission(self, request, view, obj):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        assignment = _assignment_for_review_target(obj)
        if assignment is None:
            return False
        tutor_id = getattr(assignment, "company_tutor_id", None)
        return tutor_id is not None and tutor_id == user.id and assignment_has_operational_tutor(assignment)


def assignment_has_operational_tutor(assignment):
    """Return True iff this assignment should be operated by its tutor.

    Phase 4 contract: an assignment "has an operational tutor" when both
    ``company_tutor`` is set AND the owning company has ``uses_tutors=True``.
    Without ``uses_tutors``, a stray ``company_tutor`` value is treated as
    no-op groundwork (Phase 1+2 state).
    """
    if assignment is None:
        return False
    if getattr(assignment, "company_tutor_id", None) is None:
        return False
    company = getattr(getattr(assignment, "internship", None), "company", None)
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


def assignment_operated_by_institutional_company(assignment):
    """Return True iff the company account is the operational validator.

    Company validation is only valid when the assignment is explicitly in the
    institutional-company responsibility state. A company that uses tutors but
    has an unassigned/orphaned assignment must assign a tutor instead of
    validating operational records itself.
    """
    if assignment is None:
        return False
    from internships.models import InternshipAssignment

    return (
        getattr(assignment, "assignment_operational_state", None)
        == InternshipAssignment.OPERATIONAL_INSTITUTIONAL_COMPANY
        and not assignment_has_operational_tutor(assignment)
    )


class IsCompanyOwnerObject(BasePermission):
    def has_object_permission(self, request, view, obj):
        user = request.user
        if not user or not user.is_authenticated or user.role != "company":
            return False
        owner = getattr(obj, "user", None)
        if owner is not None:
            return owner == user
        company = getattr(obj, "company", None)
        if company is not None:
            return getattr(company, "user", None) == user
        return False


class IsStudentSelfObject(BasePermission):
    def has_object_permission(self, request, view, obj):
        user = request.user
        return bool(user and user.is_authenticated and user.role == "student" and obj.student == user)


class IsStudentUser(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.role == "student")


class ReadOnly(BasePermission):
    def has_permission(self, request, view):
        return request.method in SAFE_METHODS


class CanManageDocumentTemplates(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False

        if getattr(user, "is_staff", False):
            return True

        acting_context = get_request_acting_context(request, user)
        if request.method in SAFE_METHODS:
            return acting_context in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}
        return acting_context == SUPER_DIRECTOR_CONTEXT
