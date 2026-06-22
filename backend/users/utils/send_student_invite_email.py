import logging
from django.conf import settings
from users.emails.service import send_transactional_email
from core.utils.frontend_urls import invite_student_url


logger = logging.getLogger(__name__)


def send_student_invite_email(email, token, expires_at):
    subject = "Convite para aceder à plataforma de estágios"
    invite_url = invite_student_url(token)
    expiry_text = expires_at.strftime("%d/%m/%Y") if expires_at else ""

    if settings.DEBUG:
        logger.debug("student_invite_email_url", extra={"invite_url": invite_url, "email": email})

    send_transactional_email(
        to_email=email,
        subject=subject,
        template_name_html="emails/student_invite.html",
        template_name_txt="emails/student_invite.txt",
        context={
            "invite_url": invite_url,
            "expires_at": expiry_text,
            "cta_url": invite_url,
            "cta_text": "Aceitar Convite",
        },
    )
