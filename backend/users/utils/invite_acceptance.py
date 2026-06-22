from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from users.models import Invite


def validate_student_invite_token(raw_token: str) -> Invite:
    token = (raw_token or "").strip()
    if not token:
        raise ValidationError("Token inválido.")

    token_hash = Invite.hash_token(token)
    try:
        queryset = Invite.objects.all()
        if transaction.get_connection().in_atomic_block:
            queryset = queryset.select_for_update()
        invite = queryset.get(token_hash=token_hash)
    except Invite.DoesNotExist:
        raise NotFound("Convite não encontrado.")

    if invite.status == Invite.STATUS_ACCEPTED:
        raise ValidationError({"non_field_errors": ["Convite já utilizado."]})
    if invite.status == Invite.STATUS_REVOKED:
        raise ValidationError({"non_field_errors": ["Convite revogado."]})
    if invite.status == Invite.STATUS_EXPIRED or invite.is_expired():
        if invite.status != Invite.STATUS_EXPIRED:
            invite.status = Invite.STATUS_EXPIRED
            invite.save(update_fields=["status"])
        raise ValidationError({"non_field_errors": ["Convite expirado."]})
    if invite.status != Invite.STATUS_PENDING:
        raise ValidationError("Convite inválido.")

    return invite
