from __future__ import annotations

from rest_framework.permissions import BasePermission

from core.policies import roles as policy_roles
from users.services.acting_context import (
    DIRECTOR_CONTEXT,
    SUPER_DIRECTOR_CONTEXT,
    get_request_acting_context,
)


def can_manage_student_research_consent(request) -> bool:
    """Who may *manage* (write) a student's documental research consent.

    Admins (staff/superuser) and platform admins manage everything; course
    directors and super directors manage within their acting context (scope is
    enforced separately per student in the view). Students are excluded.
    """
    user = request.user
    if policy_roles.is_admin(user) or policy_roles.is_platform_admin(user):
        return True
    return get_request_acting_context(request, user) in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}


class CanManageStudentResearchConsent(BasePermission):
    def has_permission(self, request, view):
        return can_manage_student_research_consent(request)
