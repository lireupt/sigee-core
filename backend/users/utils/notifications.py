from django.conf import settings
from django.db import transaction
from django.utils import timezone

from users.emails.service import send_transactional_email
from users.models import CompanyProfile
from users.services.notification_recipients import get_super_director_recipients_for_company
from users.services.notification_targets import super_director_company_url
from users.services.notification_types import NotificationType
from users.services.notifications import create_notifications
from core.utils.frontend_urls import company_approved_url, frontend_join

COMPANY_REGISTERED_PENDING = NotificationType.COMPANY_REGISTERED_PENDING
COMPANY_INVITE_SIGNUP_PENDING = NotificationType.COMPANY_INVITE_SIGNUP_PENDING
COMPANY_ONBOARDING_SUBMITTED_TO_DC = NotificationType.COMPANY_ONBOARDING_SUBMITTED_TO_DC
# Legacy global company activation event. Annual activation emails now live
# in CompanySchoolYearActivation and should use
# users.services.company_school_year_activation.notify_company_school_year_activation.
COMPANY_ACTIVATED = NotificationType.COMPANY_ACTIVATED
COMPANY_APPROVED_ACCOUNT = NotificationType.COMPANY_APPROVED_ACCOUNT
COMPANY_REJECTED_ACCOUNT = NotificationType.COMPANY_REJECTED_ACCOUNT

EVENT_SENT_AT_FIELDS = {
    COMPANY_REGISTERED_PENDING: "pending_email_sent_at",
    COMPANY_INVITE_SIGNUP_PENDING: "pending_email_sent_at",
    COMPANY_ONBOARDING_SUBMITTED_TO_DC: "onboarding_dc_emailed_at",
    COMPANY_ACTIVATED: "activation_email_sent_at",
    COMPANY_APPROVED_ACCOUNT: "approved_email_sent_at",
    COMPANY_REJECTED_ACCOUNT: "rejected_email_sent_at",
}


def _company_display_name(profile):
    return profile.legal_name or profile.trade_name or profile.nome_empresa or profile.user.email


def _company_email(profile):
    email = (profile.company_email or profile.contact_email or profile.user.email or "").strip()
    return email or None


def _dc_emails():
    configured = list(getattr(settings, "COMPANY_ONBOARDING_NOTIFY_EMAILS", []) or [])
    if configured:
        return configured
    default_dc = getattr(settings, "DEFAULT_DC_EMAIL", None)
    if default_dc:
        return [default_dc]
    admin_emails = [email for _, email in getattr(settings, "ADMINS", [])]
    return admin_emails or [settings.DEFAULT_FROM_EMAIL]


def _company_detail_url(profile):
    return super_director_company_url(profile)


def _notify_super_directors_about_company(
    profile,
    *,
    notification_type,
    title,
    message,
    actor=None,
    school_year=None,
    course_ids=None,
):
    create_notifications(
        recipients=get_super_director_recipients_for_company(
            profile,
            school_year=school_year,
            course_ids=course_ids,
        ),
        notification_type=notification_type,
        title=title,
        message=message,
        link=_company_detail_url(profile),
        actor=actor,
        send_email=False,
    )


def dispatch_notification(event, profile, actor=None, extra=None):
    if not profile:
        return False

    extra = extra or {}
    sent_field = EVENT_SENT_AT_FIELDS.get(event)
    if not sent_field:
        return False

    send_email = False
    with transaction.atomic():
        locked = CompanyProfile.objects.select_for_update().get(pk=profile.pk)

        if event in (COMPANY_REGISTERED_PENDING, COMPANY_INVITE_SIGNUP_PENDING):
            if locked.status != CompanyProfile.STATUS_PENDING:
                return False
        if event == COMPANY_ONBOARDING_SUBMITTED_TO_DC and not locked.onboarding_submitted_at:
            return False
        if event == COMPANY_ACTIVATED:
            return False
        if event == COMPANY_APPROVED_ACCOUNT and locked.status != CompanyProfile.STATUS_APPROVED:
            return False
        if event == COMPANY_REJECTED_ACCOUNT and locked.status != CompanyProfile.STATUS_REJECTED:
            return False

        if getattr(locked, sent_field):
            return False

        setattr(locked, sent_field, timezone.now())
        locked.save(update_fields=[sent_field, "updated_at"])
        send_email = True

    if not send_email:
        return False

    company_name = _company_display_name(locked)
    company_email = _company_email(locked)
    if event in (COMPANY_REGISTERED_PENDING, COMPANY_INVITE_SIGNUP_PENDING):
        if not company_email:
            return False
        _notify_super_directors_about_company(
            locked,
            notification_type=event,
            title="Empresa pendente de aprovação",
            message=f"A empresa {company_name} registou-se e aguarda validação.",
            actor=actor,
            school_year=extra.get("school_year"),
            course_ids=extra.get("course_ids"),
        )
        send_transactional_email(
            to_email=company_email,
            subject="[Plataforma de Estágios] Pedido em análise",
            template_name_html="emails/company_pending.html",
            template_name_txt="emails/company_pending.txt",
            context={
                "company_name": company_name,
                "invited": event == COMPANY_INVITE_SIGNUP_PENDING,
            },
        )
        return True

    if event == COMPANY_ONBOARDING_SUBMITTED_TO_DC:
        dc_emails = _dc_emails()
        subject = f"Empresa submeteu dados finais — {company_name}"
        context = {"company_name": company_name, "vat_number": locked.nif}
        _notify_super_directors_about_company(
            locked,
            notification_type=event,
            title="Empresa submeteu dados finais",
            message=f"A empresa {company_name} submeteu os dados finais de onboarding.",
            actor=actor,
            school_year=extra.get("school_year"),
            course_ids=extra.get("course_ids"),
        )
        for email in dc_emails:
            send_transactional_email(
                to_email=email,
                subject=subject,
                template_name_html="emails/company_onboarding_submitted_dc.html",
                template_name_txt="emails/company_onboarding_submitted_dc.txt",
                context=context,
            )
        return True

    if event == COMPANY_ACTIVATED:
        return False

    if event == COMPANY_APPROVED_ACCOUNT:
        if not company_email:
            return False
        login_url = company_approved_url()
        send_transactional_email(
            to_email=company_email,
            subject="[Plataforma de Estágios] Pedido aprovado",
            template_name_html="emails/company_approved.html",
            template_name_txt="emails/company_approved.txt",
            context={
                "company_name": company_name,
                "login_url": login_url,
                "cta_url": login_url,
                "cta_text": "Entrar na conta de empresa",
            },
        )
        return True

    if event == COMPANY_REJECTED_ACCOUNT:
        if not company_email:
            return False
        send_transactional_email(
            to_email=company_email,
            subject="[Plataforma de Estágios] Pedido recusado",
            template_name_html="emails/company_rejected.html",
            template_name_txt="emails/company_rejected.txt",
            context={
                "company_name": company_name,
                "rejection_reason": (locked.rejection_reason or "").strip(),
            },
        )
        return True

    return False


def dispatch_notifications(events, profile, actor=None, extra=None):
    sent_any = False
    for event in events:
        sent_any = dispatch_notification(event, profile, actor=actor, extra=extra) or sent_any
    return sent_any
