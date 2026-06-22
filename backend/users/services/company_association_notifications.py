"""Notification helpers for the manual company management governance flow.

These helpers cover the four notification types introduced when manual
company creation and course association became Super Director-gated:

- ``COMPANY_MANUAL_CREATED_PENDING_REVIEW``
- ``COMPANY_COURSE_ASSOCIATION_REQUESTED``
- ``COMPANY_APPROVED_FOR_COURSE``
- ``COMPANY_ASSOCIATION_REJECTED``

The helpers are kept separate from ``users.utils.notifications`` because
the latter is tightly coupled to the legacy global-company lifecycle
(``pending_email_sent_at`` flags, etc.) while these events live at the
company×course×year request granularity.
"""

from __future__ import annotations

from typing import Iterable, Optional

from django.contrib.auth import get_user_model

from users.models import CompanyProfile
from users.services.notification_recipients import get_super_director_recipients_for_company
from users.services.notification_targets import director_company_url, super_director_company_url
from users.services.notification_types import NotificationType
from users.services.notifications import create_notifications

User = get_user_model()


def _company_display_name(company: CompanyProfile) -> str:
    if not company:
        return ""
    return (
        company.legal_name
        or company.trade_name
        or company.nome_empresa
        or (company.company_email or "")
    )


def _course_display_name(course) -> str:
    if not course:
        return ""
    return getattr(course, "name", "") or str(course)


def _company_metadata(company: CompanyProfile, *, course=None, school_year=None, requested_by=None):
    metadata: dict = {
        "company_id": company.id,
        "company_uuid": str(company.uuid),
    }
    if course is not None:
        metadata["course_id"] = getattr(course, "id", course)
    if school_year is not None:
        metadata["school_year_id"] = getattr(school_year, "id", school_year)
        metadata["school_year_code"] = getattr(school_year, "code", "") or ""
    if requested_by is not None and getattr(requested_by, "id", None):
        metadata["requested_by_id"] = requested_by.id
    return metadata


def notify_super_directors_company_manual_created(
    *,
    company: CompanyProfile,
    course,
    school_year,
    actor,
) -> int:
    """Notify Super Directors that a DC has manually added a new company.

    Returns the number of notifications created.
    """

    if company is None or course is None or school_year is None:
        return 0
    recipients = get_super_director_recipients_for_company(
        company,
        school_year=school_year,
        course_ids=[getattr(course, "id", course)],
    )
    name = _company_display_name(company)
    course_name = _course_display_name(course)
    created = create_notifications(
        recipients=recipients,
        notification_type=NotificationType.COMPANY_MANUAL_CREATED_PENDING_REVIEW,
        title="Nova empresa adicionada pelo Diretor de Curso",
        message=(
            f"A empresa {name} foi adicionada manualmente para o curso "
            f"{course_name} e aguarda revisão/ativação."
        ),
        link=super_director_company_url(company),
        actor=actor,
        send_email=False,
        dedupe_unread=True,
        metadata=_company_metadata(
            company,
            course=course,
            school_year=school_year,
            requested_by=actor,
        ),
        dedupe_key_fields=["company_id", "course_id", "school_year_id"],
    )
    return len(created)


def notify_super_directors_course_association_requested(
    *,
    company: CompanyProfile,
    course,
    school_year,
    actor,
) -> int:
    """Notify Super Directors that a DC asked to associate an existing
    company to their course."""

    if company is None or course is None or school_year is None:
        return 0
    recipients = get_super_director_recipients_for_company(
        company,
        school_year=school_year,
        course_ids=[getattr(course, "id", course)],
    )
    name = _company_display_name(company)
    course_name = _course_display_name(course)
    created = create_notifications(
        recipients=recipients,
        notification_type=NotificationType.COMPANY_COURSE_ASSOCIATION_REQUESTED,
        title="Pedido de associação de empresa a curso",
        message=(
            f"O Diretor pediu para associar a empresa {name} ao curso "
            f"{course_name}."
        ),
        link=super_director_company_url(company),
        actor=actor,
        send_email=False,
        dedupe_unread=True,
        metadata=_company_metadata(
            company,
            course=course,
            school_year=school_year,
            requested_by=actor,
        ),
        dedupe_key_fields=["company_id", "course_id", "school_year_id"],
    )
    return len(created)


def notify_director_company_approved_for_course(
    *,
    company: CompanyProfile,
    course,
    school_year,
    director: Optional[User],
    actor,
) -> int:
    """Notify the Director who raised the request that it has been approved."""

    if company is None or course is None or director is None:
        return 0
    name = _company_display_name(company)
    course_name = _course_display_name(course)
    created = create_notifications(
        recipients=[director],
        notification_type=NotificationType.COMPANY_APPROVED_FOR_COURSE,
        title="Empresa ativada para o seu curso",
        message=(
            f"A empresa {name} foi ativada para o curso {course_name}. Já "
            "pode criar propostas e gerir estágios."
        ),
        link=director_company_url(company),
        actor=actor,
        send_email=False,
        dedupe_unread=True,
        metadata=_company_metadata(
            company,
            course=course,
            school_year=school_year,
            requested_by=director,
        ),
        dedupe_key_fields=["company_id", "course_id", "school_year_id"],
    )
    return len(created)


def notify_director_company_association_rejected(
    *,
    company: CompanyProfile,
    course,
    school_year,
    director: Optional[User],
    actor,
    rejection_reason: str = "",
) -> int:
    if company is None or course is None or director is None:
        return 0
    name = _company_display_name(company)
    course_name = _course_display_name(course)
    reason_suffix = f" Motivo: {rejection_reason.strip()}" if (rejection_reason or "").strip() else ""
    created = create_notifications(
        recipients=[director],
        notification_type=NotificationType.COMPANY_ASSOCIATION_REJECTED,
        title="Pedido de associação rejeitado",
        message=(
            f"O pedido de ativação/associação da empresa {name} ao curso "
            f"{course_name} foi rejeitado.{reason_suffix}"
        ),
        link=director_company_url(company),
        actor=actor,
        send_email=False,
        dedupe_unread=True,
        metadata={
            **_company_metadata(
                company,
                course=course,
                school_year=school_year,
                requested_by=director,
            ),
            "rejection_reason": (rejection_reason or "").strip(),
        },
        dedupe_key_fields=["company_id", "course_id", "school_year_id"],
    )
    return len(created)
