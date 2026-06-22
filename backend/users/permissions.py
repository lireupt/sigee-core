from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import BasePermission
from users.models import CompanyProfile
from users.services.acting_context import DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT, get_request_acting_context
from users.services.company_school_year_activation import ensure_company_operational_activation
from core.policies import abilities as policy_abilities
from core.policies import roles as policy_roles


class IsCompany(BasePermission):
    """
    Permite o acesso apenas a utilizadores autenticados com role='company'
    """

    def has_permission(self, request, view):
        return policy_roles.is_company(request.user)


class IsCompanyInstitutionalUser(BasePermission):
    """Restricts access to the institutional company account.

    Phase 2 endpoints for managing tutors, locations and company settings
    must remain strictly institutional. Tutors (``role="company_tutor"``)
    are explicitly rejected here so they cannot manage themselves or other
    tutors.

    A clear ``PermissionDenied`` is raised for authenticated tutors so the
    response message communicates intent, instead of the generic 403 that a
    silent ``False`` would produce.
    """

    message = "Apenas a conta institucional da empresa pode aceder a este recurso."

    def has_permission(self, request, view):
        user = request.user
        if not policy_roles.is_authenticated(user):
            return False
        if policy_roles.is_company_tutor(user):
            raise PermissionDenied(
                "Os tutores não podem gerir tutores, unidades ou definições da empresa."
            )
        return policy_roles.is_company(user)


class IsDirector(BasePermission):
    """Allows access only to directors or admin users."""

    def has_permission(self, request, view):
        if policy_roles.is_admin(request.user):
            return True
        return get_request_acting_context(request, request.user) == DIRECTOR_CONTEXT


class CompanyIsValidated(BasePermission):
    """
    Bloqueia empresas com perfil pendente/rejeitado para endpoints protegidos.
    Permite outros roles sem restrição.
    """

    def has_permission(self, request, view):
        try:
            return IsApprovedCompany().has_permission(request, view)
        except PermissionDenied:
            return False


class IsApprovedCompany(BasePermission):
    """
    Permits access only for authenticated companies with status APPROVED.
    Raises explicit PermissionDenied for pending/rejected companies.
    """

    message = "Conta de empresa não aprovada."

    def has_permission(self, request, view):
        user = request.user
        if not policy_roles.is_authenticated(user):
            return False
        if not policy_roles.is_company(user):
            return True

        profile = getattr(user, "company_profile", None)
        if not profile:
            raise PermissionDenied("Perfil de empresa não encontrado.")

        try:
            profile.refresh_from_db(fields=["status", "rejection_reason"])
        except Exception:
            pass

        if profile.status == CompanyProfile.STATUS_APPROVED:
            return True
        if profile.status == CompanyProfile.STATUS_REJECTED:
            raise PermissionDenied(profile.rejection_reason or "Conta de empresa rejeitada.")
        raise PermissionDenied("Conta de empresa pendente de validação do Super Diretor.")


class IsOperationallyActiveCompany(BasePermission):
    message = "Empresa não ativa no ano letivo ativo."

    def has_permission(self, request, view):
        user = request.user
        if not policy_roles.is_authenticated(user):
            return False
        if not policy_roles.is_company(user):
            return True

        profile = getattr(user, "company_profile", None)
        if not profile:
            raise PermissionDenied("Perfil de empresa não encontrado.")

        try:
            ensure_company_operational_activation(company=profile)
        except ValidationError as exc:
            detail = getattr(exc, "detail", None)
            if isinstance(detail, dict):
                message = detail.get("detail") or "Empresa não ativa no ano letivo ativo."
            else:
                message = str(detail or exc)
            raise PermissionDenied(message)
        return True


class IsDirectorOrAdmin(BasePermission):
    """Allows access to course directors and admin users."""

    def has_permission(self, request, view):
        user = request.user
        acting_context = get_request_acting_context(request, user)
        return bool(
            policy_roles.is_admin(user)
            or acting_context in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}
        )

    
class IsSuperDirector(BasePermission):
    """Allows access only to super directors or admin users."""

    def has_permission(self, request, view):
        if policy_roles.is_admin(request.user):
            return True
        return get_request_acting_context(request, request.user) == SUPER_DIRECTOR_CONTEXT
    
class IsDirectorOrSuperDirector(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        acting_context = get_request_acting_context(request, user)
        return bool(
            policy_roles.is_admin(user)
            or acting_context in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}
        )


class CanInviteStudents(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        if policy_roles.is_admin(user):
            return True
        return get_request_acting_context(request, user) in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}


class CanInviteDirectors(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        if policy_roles.is_admin(user):
            return True
        return get_request_acting_context(request, user) == SUPER_DIRECTOR_CONTEXT


class CanInviteCompanies(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        if policy_roles.is_admin(user):
            return True
        return get_request_acting_context(request, user) in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}


class CanOverrideTimesheets(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        if policy_roles.is_admin(user):
            return True
        return get_request_acting_context(request, user) == SUPER_DIRECTOR_CONTEXT


class CanManagePlatformAdmins(BasePermission):
    def has_permission(self, request, view):
        return policy_abilities.can_manage_platform_admins(request.user)
