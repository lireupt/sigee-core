from django.conf import settings
from users.emails.service import send_transactional_email
from core.utils.frontend_urls import password_reset_url


def send_company_password_reset_email(email: str, uid: str, token: str):
    reset_url = password_reset_url(token, uid=uid)
    ttl = getattr(settings, "COMPANY_PASSWORD_RESET_TOKEN_TTL", None)
    ttl_minutes = int(ttl.total_seconds() // 60) if ttl else 60

    subject = "Redefinição de password — Plataforma de Estágios"
    send_transactional_email(
        to_email=email,
        subject=subject,
        template_name_html="emails/company_password_reset.html",
        template_name_txt="emails/company_password_reset.txt",
        context={
            "reset_url": reset_url,
            "ttl_minutes": ttl_minutes,
            "cta_url": reset_url,
            "cta_text": "Redefinir password",
        },
    )
