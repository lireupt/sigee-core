from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from core.institution.config import get_platform_name


def send_transactional_email(
    to_email: str,
    subject: str,
    template_name_html: str,
    template_name_txt: str,
    context: dict,
):
    context = {
        "platform_name": get_platform_name(),
        **(context or {}),
    }
    text_body = render_to_string(template_name_txt, context).strip()
    html_body = render_to_string(template_name_html, context)

    message = EmailMultiAlternatives(
        subject,
        text_body,
        settings.DEFAULT_FROM_EMAIL,
        [to_email],
    )
    message.attach_alternative(html_body, "text/html")
    message.send()
    return message
