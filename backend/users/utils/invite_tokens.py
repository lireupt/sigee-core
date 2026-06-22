from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError, PermissionDenied

from users.models import Invitation


def _hash_raw_token(raw_token):
    if not raw_token:
        return None
    return Invitation.hash_token(raw_token)


def validate_invite_token(token):
    if not token:
        raise NotFound("Convite inválido.")

    try:
        token_hash = _hash_raw_token(token)
        queryset = Invitation.objects.all()
        if transaction.get_connection().in_atomic_block:
            queryset = queryset.select_for_update()
        invitation = queryset.filter(token_hash=token_hash).first()
    except (TypeError, ValueError):
        raise NotFound("Convite inválido.")

    if not invitation:
        raise NotFound("Convite inválido.")

    now = timezone.now()
    if invitation.accepted:
        raise ValidationError({"non_field_errors": ["Convite já utilizado."]})
    if invitation.revoked_at:
        raise ValidationError({"non_field_errors": ["Convite revogado."]})
    if invitation.expires_at and invitation.expires_at <= now:
        if not invitation.revoked_at:
            invitation.revoked_at = now
            invitation.save(update_fields=["revoked_at"])
        raise ValidationError({"non_field_errors": ["Convite expirado."]})

    return invitation


def validate_company_invite_acceptance(invitation_token, company_email, user_lookup=None):
    if not invitation_token:
        raise ValidationError({"non_field_errors": ["Convite obrigatório."]})

    try:
        token_hash = _hash_raw_token(invitation_token)
        queryset = Invitation.objects.all()
        if transaction.get_connection().in_atomic_block:
            queryset = queryset.select_for_update()
        invitation = queryset.filter(token_hash=token_hash).first()
    except (TypeError, ValueError):
        raise NotFound("Convite inválido.")

    if not invitation:
        raise NotFound("Convite inválido.")

    now = timezone.now()
    if invitation.accepted:
        raise ValidationError({"non_field_errors": ["Convite já utilizado."]})
    if invitation.revoked_at:
        raise ValidationError({"non_field_errors": ["Convite revogado."]})
    if invitation.expires_at and invitation.expires_at <= now:
        invitation.revoked_at = now
        invitation.save(update_fields=["revoked_at"])
        raise ValidationError({"non_field_errors": ["Convite expirado."]})

    if invitation.role != "company":
        raise PermissionDenied("Convite inválido.")

    existing_user = None
    if user_lookup:
        existing_user = user_lookup(invitation.email)
        if existing_user and existing_user.role != "company":
            from users.utils.exceptions import RoleConflict
            raise RoleConflict()

    if (
        company_email
        and invitation.email.lower().strip() != company_email.lower().strip()
        and not (existing_user and existing_user.role == "company")
    ):
        raise PermissionDenied("Email do convite não corresponde.")

    return invitation
