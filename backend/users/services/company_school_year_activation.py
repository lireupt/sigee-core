from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from users.models import CompanyProfile, CompanySchoolYearActivation
from users.utils.send_company_status_email import send_company_activated_email
from users.utils.school_years import ActiveSchoolYearResolutionError, get_active_school_year

COMPANY_DEACTIVATION_BLOCKING_ASSIGNMENT_STATUSES = (
    "accepted",
    "interruption_requested",
)


def get_company_school_year_activation(*, company, school_year):
    if not company or not school_year:
        return None
    return CompanySchoolYearActivation.objects.filter(company=company, school_year=school_year).first()


def is_company_active_for_school_year(*, company, school_year):
    activation = get_company_school_year_activation(company=company, school_year=school_year)
    return bool(activation and activation.is_active)


def ensure_company_operational_activation(*, company):
    try:
        school_year = get_active_school_year()
    except ActiveSchoolYearResolutionError:
        raise ValidationError({"detail": "Não existe um ano letivo ativo. Ative primeiro um ano letivo."})

    if not is_company_active_for_school_year(company=company, school_year=school_year):
        raise ValidationError(
            {
                "detail": "A empresa não está ativa no ano letivo ativo.",
                "school_year": school_year.code,
            }
        )
    return school_year


def get_company_school_year_activation_payload(*, company, school_year):
    activation = get_company_school_year_activation(company=company, school_year=school_year)
    return {
        "school_year": school_year.code if school_year else "",
        "is_active": bool(activation and activation.is_active),
        "activated_at": activation.activated_at if activation and activation.is_active else None,
    }


def count_blocking_company_assignments_for_school_year(*, company, school_year):
    if not company or not school_year:
        return 0

    from internships.models import InternshipAssignment

    return InternshipAssignment.objects.filter(
        internship__company=company,
        enrollment__school_year=school_year,
        status__in=COMPANY_DEACTIVATION_BLOCKING_ASSIGNMENT_STATUSES,
    ).count()


def activate_company_for_school_year(*, company, school_year, actor=None):
    changed = False
    with transaction.atomic():
        locked_company = CompanyProfile.objects.select_for_update().get(pk=company.pk)
        activation, created = CompanySchoolYearActivation.objects.select_for_update().get_or_create(
            company=locked_company,
            school_year=school_year,
            defaults={
                "is_active": True,
                "activated_at": timezone.now(),
                "activated_by": actor,
            },
        )
        if created:
            changed = True
        elif not activation.is_active:
            activation.is_active = True
            activation.activated_at = timezone.now()
            activation.activated_by = actor
            activation.save(update_fields=["is_active", "activated_at", "activated_by", "updated_at"])
            changed = True

        # Compatibility bridge while the rest of the platform still checks
        # the legacy global activation status.
        if locked_company.activation_status != CompanyProfile.ACTIVATION_ACTIVE:
            locked_company.activation_status = CompanyProfile.ACTIVATION_ACTIVE
            locked_company.save(update_fields=["activation_status", "updated_at"])

    return activation, changed


def deactivate_company_for_school_year(*, company, school_year, actor=None):
    changed = False
    activation = None
    with transaction.atomic():
        locked_company = CompanyProfile.objects.select_for_update().get(pk=company.pk)
        blocking_assignment_count = count_blocking_company_assignments_for_school_year(
            company=locked_company,
            school_year=school_year,
        )
        if blocking_assignment_count > 0:
            raise ValidationError(
                {
                    "detail": (
                        "A empresa não pode ser desativada no ano letivo ativo enquanto existirem "
                        "estágios em curso ou pedidos de interrupção pendentes."
                    ),
                    "active_school_year": school_year.code,
                    "blocking_assignment_count": blocking_assignment_count,
                    "blocking_assignment_statuses": list(COMPANY_DEACTIVATION_BLOCKING_ASSIGNMENT_STATUSES),
                }
            )
        activation = CompanySchoolYearActivation.objects.select_for_update().filter(
            company=locked_company,
            school_year=school_year,
        ).first()
        if activation and activation.is_active:
            activation.is_active = False
            # Preserve the legacy global activation status and the original
            # activation audit fields. Annual participation is the write path
            # being changed here, not the broader company lifecycle state.
            activation.save(update_fields=["is_active", "updated_at"])
            changed = True

    return activation, changed


def notify_company_school_year_activation(*, activation):
    if not activation or not activation.is_active:
        return False
    if activation.activation_email_sent_at:
        return False

    email = (
        activation.company.company_email
        or activation.company.contact_email
        or activation.company.user.email
        or ""
    ).strip()
    if not email:
        return False

    company_name = (
        activation.company.legal_name
        or activation.company.trade_name
        or activation.company.nome_empresa
        or email
    )
    send_company_activated_email(
        email,
        company_name=company_name,
        school_year_code=activation.school_year.code,
    )
    activation.activation_email_sent_at = timezone.now()
    activation.save(update_fields=["activation_email_sent_at", "updated_at"])
    return True
