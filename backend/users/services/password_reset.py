from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from users.models import PasswordResetToken, PasswordResetAudit
from users.utils.send_company_password_reset_email import send_company_password_reset_email


def send_company_password_reset(user, request_ip=None, triggered_by=None, source="api", audit=False):
    now = timezone.now()
    PasswordResetToken.objects.filter(user=user, used_at__isnull=True).update(used_at=now)
    raw_token, reset_token = PasswordResetToken.issue_for_user(
        user=user,
        request_ip=request_ip,
    )
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    send_company_password_reset_email(user.email, uid, raw_token)
    if audit:
        PasswordResetAudit.objects.create(
            user=user,
            triggered_by=triggered_by,
            request_ip=request_ip,
            source=source,
        )
    return raw_token, reset_token
