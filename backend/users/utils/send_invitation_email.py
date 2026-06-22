import logging
from django.conf import settings
from users.emails.service import send_transactional_email
from core.utils.frontend_urls import (
    invite_company_url,
    invite_director_url,
    invite_student_url,
    invite_tutor_url,
)


logger = logging.getLogger(__name__)

ROLE_LABELS = {
    "student": "Aluno",
    "course_director": "Diretor de Curso",
    "director": "Diretor de Curso",
    "super_director": "Super Diretor",
    "company": "Empresa",
    "staff_technician": "Técnico",
    "company_tutor": "Tutor da empresa",
}


def send_invitation_email(
    email,
    token,
    role,
    *,
    company_name="",
    location_name="",
    position="",
):
    normalized_role = (role or "").strip().lower()
    label = ROLE_LABELS.get(normalized_role, normalized_role or "utilizador")
    subject = f"[Plataforma de Estágios] Convite para se registar como {label}"
    headline = f"Convite para se registar como {label}"
    intro_text = "Foi convidado(a) a utilizar a Plataforma de Estágios."
    cta_text = "Aceitar Convite"
    if normalized_role == "company":
        invite_url = invite_company_url(token)
    elif normalized_role == "company_tutor":
        invite_url = invite_tutor_url(token)
        subject = "[Plataforma de Estágios] Convite para se registar como Tutor da empresa"
        headline = "Convite para se registar como Tutor da empresa"
        company_fragment = f" pela empresa {company_name}" if company_name else ""
        intro_text = (
            f"Foi convidado(a){company_fragment} para acompanhar estágios como "
            "Tutor da empresa na Plataforma de Estágios."
        )
    elif normalized_role in {"director", "course_director", "super_director", "staff_technician"}:
        invite_url = invite_director_url(token)
    else:
        invite_url = invite_student_url(token)

    if settings.DEBUG:
        logger.debug("invitation_email_url", extra={"invite_url": invite_url, "email": email, "role": normalized_role})

    send_transactional_email(
        to_email=email,
        subject=subject,
        template_name_html="emails/invitation.html",
        template_name_txt="emails/invitation.txt",
        context={
            "invite_url": invite_url,
            "role": label,
            "headline": headline,
            "intro_text": intro_text,
            "location_name": location_name,
            "position": position,
            "cta_url": invite_url,
            "cta_text": cta_text,
        },
    )
