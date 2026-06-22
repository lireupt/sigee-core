from rest_framework.permissions import BasePermission

from users.services.acting_context import DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT, get_request_acting_context

from . import abilities, roles


class IsSuperDirector(BasePermission):
    def has_permission(self, request, view):
        if roles.is_admin(request.user):
            return True
        return get_request_acting_context(request, request.user) == SUPER_DIRECTOR_CONTEXT


class IsDirectorOrSuperDirector(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        acting_context = get_request_acting_context(request, user)
        return bool(
            roles.is_admin(user)
            or acting_context in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}
        )


class CanInviteStudents(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        if roles.is_admin(user):
            return True
        return get_request_acting_context(request, user) in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}


class CanInviteDirectors(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        if roles.is_admin(user):
            return True
        return get_request_acting_context(request, user) == SUPER_DIRECTOR_CONTEXT


class CanInviteCompanies(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        if roles.is_admin(user):
            return True
        return get_request_acting_context(request, user) in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}


class CanOverrideTimesheets(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        if roles.is_admin(user):
            return True
        return get_request_acting_context(request, user) == SUPER_DIRECTOR_CONTEXT
