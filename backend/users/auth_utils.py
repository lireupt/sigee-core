from datetime import timedelta
import secrets
from django.db import models
from django.conf import settings
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied
from core.institution.auth import is_allowed_email_domain
from core.institution.config import get_school_email_domain, get_student_email_pattern
from users.models import CompanyProfile, Invitation, RoleChangeLog, User


def ensure_company_is_approved(user):
    if not user or user.role != "company":
        return
    profile = getattr(user, "company_profile", None)
    if not profile:
        raise PermissionDenied("Perfil de empresa em falta.")

    try:
        profile.refresh_from_db(fields=["status", "rejection_reason"])
    except Exception:
        pass

    if profile.status == CompanyProfile.STATUS_APPROVED:
        return
    if profile.status == CompanyProfile.STATUS_REJECTED:
        raise PermissionDenied("A sua conta não foi aprovada. Consulte o seu email para mais detalhes ou contacte a escola.")
    raise PermissionDenied("Conta de empresa pendente de aprovação.")


def refresh_expired(invitation):
    if invitation.expires_at and invitation.expires_at <= timezone.now():
        return True
    return False


def get_refresh_cookie_settings():
    refresh_lifetime = getattr(settings, "SIMPLE_JWT", {}).get(
        "REFRESH_TOKEN_LIFETIME", timedelta(days=7)
    )
    max_age = int(refresh_lifetime.total_seconds())
    secure = not settings.DEBUG
    samesite = "Lax"
    return {"max_age": max_age, "secure": secure, "samesite": samesite}


XSRF_COOKIE_NAME = "XSRF-TOKEN"


def generate_xsrf_token() -> str:
    return secrets.token_urlsafe(32)


def set_xsrf_cookie(response, xsrf_token: str | None = None):
    opts = get_refresh_cookie_settings()
    token_to_set = xsrf_token or generate_xsrf_token()
    response.set_cookie(
        XSRF_COOKIE_NAME,
        token_to_set,
        httponly=False,
        secure=opts["secure"],
        samesite=opts["samesite"],
        max_age=opts["max_age"],
        path="/",
    )
    return token_to_set


def clear_xsrf_cookie(response):
    opts = get_refresh_cookie_settings()
    response.delete_cookie(
        XSRF_COOKIE_NAME,
        path="/",
        samesite=opts["samesite"],
    )


def require_xsrf_token(request):
    cookie_token = request.COOKIES.get(XSRF_COOKIE_NAME)
    header_token = request.headers.get("X-XSRF-TOKEN")
    if not cookie_token or not header_token or cookie_token != header_token:
        raise PermissionDenied("Token XSRF em falta ou inválido.")
    return header_token


def log_role_change(user: User, old_role: str, new_role: str, changed_by: User | None = None):
    if not user or old_role == new_role:
        return
    valid_roles = {choice[0] for choice in User.ROLE_CHOICES}
    if new_role not in valid_roles or old_role not in valid_roles:
        raise ValueError("Role inválida.")
    RoleChangeLog.objects.create(
        user=user,
        old_role=old_role,
        new_role=new_role,
        changed_by=changed_by,
    )


def update_user_role(
    user: User,
    new_role: str,
    actor: User | None = None,
    changed_by: User | None = None,
    **_kwargs,
):
    if not user:
        raise ValueError("Utilizador obrigatório.")
    if new_role == user.role:
        return user
    old_role = user.role
    user.role = new_role
    user.save(update_fields=["role"])
    if changed_by is None and actor is not None:
        changed_by = actor
    log_role_change(user, old_role, new_role, changed_by=changed_by)
    return user


SCHOOL_DOMAIN = get_school_email_domain()


def is_school_domain(email: str) -> bool:
    return is_allowed_email_domain(email)


def is_student_email(email: str) -> bool:
    return bool(email and get_student_email_pattern().match(email.strip().lower()))


def get_active_invitation_for_email(email: str, allowed_roles: list[str]):
    now = timezone.now()
    invitation = (
        Invitation.objects.filter(
            email__iexact=email,
            role__in=allowed_roles,
            accepted=False,
            revoked_at__isnull=True,
        )
        .filter(models.Q(expires_at__isnull=True) | models.Q(expires_at__gt=now))
        .order_by("created_at")
        .first()
    )
    return invitation


def require_valid_invitation(email: str, allowed_roles: list[str]) -> Invitation:
    invitation = get_active_invitation_for_email(email, allowed_roles)
    if not invitation:
        raise PermissionDenied("A sua conta não tem convite ativo. Contacte o Diretor de Curso.")
    return invitation


def accept_invitation(invitation: Invitation):
    if not invitation:
        return
    invitation.accepted = True
    invitation.save(update_fields=["accepted"])
    try:
        import logging

        logger = logging.getLogger(__name__)
        logger.warning(
            "legacy_invitation_accepted",
            extra={
                "event": "legacy_invitation_accepted",
                "invitation_id": invitation.id,
                "email": invitation.email,
                "role": invitation.target_role or invitation.role,
            },
        )
    except Exception:
        pass
