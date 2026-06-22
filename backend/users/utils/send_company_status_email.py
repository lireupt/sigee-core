from users.emails.service import send_transactional_email
from core.utils.frontend_urls import company_approved_url, frontend_join

from users.models import CompanyProfile


def _fallback_company_name(company_name, email):
    return company_name or email or "A sua empresa"


def _profile_display_name(profile):
    if not profile:
        return ""
    return (
        getattr(profile, "legal_name", "")
        or getattr(profile, "trade_name", "")
        or getattr(profile, "nome_empresa", "")
    )


def send_company_pending_email(email, company_name=None, invited=False):
    company_name = _fallback_company_name(company_name, email)
    subject = "[Plataforma de Estágios] Pedido em análise"

    send_transactional_email(
        to_email=email,
        subject=subject,
        template_name_html="emails/company_pending.html",
        template_name_txt="emails/company_pending.txt",
        context={
            "company_name": company_name,
            "invited": invited,
        },
    )


def send_company_approved_email(email, company_name=None, login_url=None):
    company_name = _fallback_company_name(company_name, email)
    login_url = login_url or company_approved_url()
    subject = "[Plataforma de Estágios] Pedido aprovado"

    send_transactional_email(
        to_email=email,
        subject=subject,
        template_name_html="emails/company_approved.html",
        template_name_txt="emails/company_approved.txt",
        context={
            "company_name": company_name,
            "login_url": login_url,
            "cta_url": login_url,
            "cta_text": "Entrar na conta de empresa",
        },
    )


def send_company_activated_email(email, company_name=None, dashboard_url=None, school_year_code=""):
    company_name = _fallback_company_name(company_name, email)
    dashboard_url = dashboard_url or frontend_join("/company/dashboard")
    subject = "Conta ativada — já pode gerir ofertas de estágio"

    send_transactional_email(
        to_email=email,
        subject=subject,
        template_name_html="emails/company_activated.html",
        template_name_txt="emails/company_activated.txt",
        context={
            "company_name": company_name,
            "school_year_code": school_year_code or "",
            "dashboard_url": dashboard_url,
            "cta_url": dashboard_url,
            "cta_text": "Aceder à área da empresa",
        },
    )


def send_company_onboarding_submitted_emails(profile):
    if not profile:
        return False

    company_name = _profile_display_name(profile)
    nif = profile.nif

    dc_emails = []
    default_dc = getattr(settings, "DEFAULT_DC_EMAIL", None)
    if default_dc:
        dc_emails = [default_dc]
    if not dc_emails:
        dc_emails = [email for _, email in getattr(settings, "ADMINS", [])] or [settings.DEFAULT_FROM_EMAIL]

    subject_dc = f"Empresa submeteu dados finais — {company_name}"
    context_dc = {"company_name": company_name, "vat_number": nif}
    for email in dc_emails:
        send_transactional_email(
            to_email=email,
            subject=subject_dc,
            template_name_html="emails/company_onboarding_submitted_dc.html",
            template_name_txt="emails/company_onboarding_submitted_dc.txt",
            context=context_dc,
        )
    return True


def send_company_rejected_email(email, company_name=None, rejection_reason=None):
    company_name = _fallback_company_name(company_name, email)
    subject = "[Plataforma de Estágios] Pedido recusado"
    rejection_text = rejection_reason.strip() if rejection_reason else ""

    send_transactional_email(
        to_email=email,
        subject=subject,
        template_name_html="emails/company_rejected.html",
        template_name_txt="emails/company_rejected.txt",
        context={
            "company_name": company_name,
            "rejection_reason": rejection_text,
        },
    )


def send_company_status_email(profile, old_status, new_status, invited=False):
    if not profile or old_status == new_status:
        return False

    email = profile.user.email
    company_name = _profile_display_name(profile)

    if new_status == CompanyProfile.STATUS_PENDING:
        send_company_pending_email(email=email, company_name=company_name, invited=invited)
        return True
    if new_status == CompanyProfile.STATUS_APPROVED:
        send_company_approved_email(email=email, company_name=company_name)
        return True
    if new_status == CompanyProfile.STATUS_REJECTED:
        send_company_rejected_email(
            email=email,
            company_name=company_name,
            rejection_reason=profile.rejection_reason,
        )
        return True
    return False
