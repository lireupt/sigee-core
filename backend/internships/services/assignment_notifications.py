from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from django.contrib.auth import get_user_model
from django.db import transaction

from internships.models import InternshipAssignment, InternshipDailyLogEntry, InternshipExpectedDayException
from internships.permissions import assignment_has_operational_tutor
from internships.services.assignment_completion_checklist import build_assignment_completion_checklist
from internships.services.expected_day_reconciliation import (
    count_missing_expected_days,
    reconcile_expected_days_for_assignment,
)
from users.services import notification_identities
from users.services.notification_targets import (
    company_assignment_url,
    director_assignment_url,
    director_pending_daily_logs_url,
    director_pending_exceptions_url,
    student_daily_log_url,
    tutor_assignment_url,
)
from users.services.notification_types import ASSIGNMENT_OPERATIONAL_TYPES, NotificationType
from users.services.notifications import (
    assignment_operational_director_users,
    create_notification_once,
    mark_unread_notifications_read,
)

User = get_user_model()


@dataclass(frozen=True)
class NotificationSpec:
    recipient: User
    notification_type: str
    title: str
    message: str
    target_url: str
    identity: notification_identities.NotificationIdentity
    delivery: str = "actionable"


@dataclass(frozen=True)
class AssignmentOperationalNotificationRecipients:
    """Recipients split by responsibility, not by visibility.

    ``actionable_users`` are the users expected to resolve operational work.
    ``supervision_users`` keep audit visibility and override capability.
    ``company_fyi_user`` is deliberately read-only for daily-log/exception
    workflows because the institutional company account has no review endpoint.
    """

    student: User
    directors: list[User]
    tutor: User | None
    company_fyi_user: User | None

    @property
    def actionable_users(self) -> list[User]:
        return [self.tutor] if self.tutor else self.directors

    @property
    def supervision_users(self) -> list[User]:
        return self.directors if self.tutor else []


def _student_user(assignment: InternshipAssignment) -> User:
    return assignment.enrollment.student_profile.user


def _director_users(assignment: InternshipAssignment) -> list[User]:
    return assignment_operational_director_users(assignment)


def _operational_tutor(assignment: InternshipAssignment) -> User | None:
    """Return the tutor that should receive actionable notifications.

    Phase 4 contract: a tutor is considered the operational owner of the
    assignment only when ``company_tutor`` is set **and** the owning
    company has ``uses_tutors=True``. Without that opt-in, the tutor
    reference (Phase 1 groundwork) is ignored by the notification pipeline.
    """
    return assignment.company_tutor if assignment_has_operational_tutor(assignment) else None


def _company_fyi_user(assignment: InternshipAssignment) -> User | None:
    """Institutional company visibility is FYI/read-only for operational queues."""
    company = getattr(assignment.internship, "company", None)
    return getattr(company, "user", None) if company else None


def _dedupe_users(users: Iterable[User]) -> list[User]:
    seen: dict[int, User] = {}
    for user in users:
        seen.setdefault(user.id, user)
    return list(seen.values())


def _documents_item(checklist):
    return next((item for item in checklist["items"] if item["key"] == "documents"), None)


def resolve_assignment_operational_notification_recipients(
    assignment: InternshipAssignment,
) -> AssignmentOperationalNotificationRecipients:
    return AssignmentOperationalNotificationRecipients(
        student=_student_user(assignment),
        directors=_dedupe_users(_director_users(assignment)),
        tutor=_operational_tutor(assignment),
        company_fyi_user=_company_fyi_user(assignment),
    )


def _upsert_unread_notification(spec: NotificationSpec):
    metadata = {
        **spec.identity.metadata,
        "notification_delivery": spec.delivery,
    }
    return create_notification_once(
        recipient=spec.recipient,
        notification_type=spec.notification_type,
        title=spec.title,
        message=spec.message,
        link=spec.target_url,
        dedupe_unread=True,
        metadata=metadata,
        dedupe_key_fields=spec.identity.dedupe_key_fields,
    )


def _managed_notification_types():
    return list(ASSIGNMENT_OPERATIONAL_TYPES)


def cleanup_assignment_notifications_for_user(assignment, user):
    if not user:
        return 0

    from users.services.notification_targets import tutor_assignment_url

    target_url = tutor_assignment_url(assignment)
    updated = 0
    for notification_type in _managed_notification_types():
        identity = _identity_for_type(notification_type, assignment)
        updated += mark_unread_notifications_read(
            recipients=[user],
            notification_type=notification_type,
            link=target_url,
            metadata=identity.metadata,
        ) or 0
    identity = notification_identities.final_evaluation_pending(assignment)
    updated += mark_unread_notifications_read(
        recipients=[user],
        notification_type=NotificationType.FINAL_EVALUATION_PENDING,
        link=target_url,
        metadata=identity.metadata,
    ) or 0
    return updated


def _identity_for_type(notification_type: str, assignment) -> notification_identities.NotificationIdentity:
    builders = {
        NotificationType.MISSING_DAILY_LOGS: notification_identities.missing_daily_logs,
        NotificationType.INTERNSHIP_DAILY_LOG_MISSING: notification_identities.internship_daily_log_missing,
        NotificationType.PENDING_DAILY_LOG_REVIEW: notification_identities.pending_daily_log_review,
        NotificationType.PENDING_EXCEPTION: notification_identities.pending_exception,
        NotificationType.REQUIRED_DOCUMENT_MISSING: notification_identities.required_document_missing,
        NotificationType.READY_TO_COMPLETE: notification_identities.ready_to_complete,
    }
    return builders[notification_type](assignment)


@transaction.atomic
def sync_assignment_notifications(assignment):
    """Create or refresh unread operational notifications for one assignment.

    Operational responsibility is single-owner by default:
    - with an active operational tutor, the tutor receives actionable work;
    - without one, scoped DC/Super DC users receive actionable work;
    - the institutional company receives only FYI/read-only copies for
      workflows where it has no review endpoint.
    DC users always keep visibility and override capability through their
    own endpoints; when a tutor exists, their notifications use supervision
    wording instead of action wording.
    """
    reconcile_expected_days_for_assignment(assignment)
    checklist = build_assignment_completion_checklist(assignment)
    recipients = resolve_assignment_operational_notification_recipients(assignment)
    student = recipients.student
    directors = recipients.directors
    tutor = recipients.tutor
    company_fyi = recipients.company_fyi_user
    specs: list[NotificationSpec] = []

    student_url = student_daily_log_url()
    director_url = director_assignment_url(assignment)
    tutor_url = tutor_assignment_url(assignment) if tutor else ""
    company_url = company_assignment_url(assignment) if company_fyi else ""

    def _director_target_url(notification_type: str) -> str:
        if notification_type == NotificationType.PENDING_DAILY_LOG_REVIEW:
            return director_pending_daily_logs_url(assignment)
        if notification_type == NotificationType.PENDING_EXCEPTION:
            return director_pending_exceptions_url(assignment)
        return director_url

    def _target_url_for(user: User, notification_type: str) -> str:
        if tutor and user.id == tutor.id:
            return tutor_url
        return _director_target_url(notification_type)

    def _emit_actionable(notification_type: str, title: str, message: str):
        identity = _identity_for_type(notification_type, assignment)
        for user in recipients.actionable_users:
            specs.append(
                NotificationSpec(
                    recipient=user,
                    notification_type=notification_type,
                    title=title,
                    message=message,
                    target_url=_target_url_for(user, notification_type),
                    identity=identity,
                    delivery="actionable",
                )
            )

    def _emit_supervision(notification_type: str, title: str, message: str):
        if not recipients.supervision_users:
            return
        identity = _identity_for_type(notification_type, assignment)
        for director in recipients.supervision_users:
            specs.append(
                NotificationSpec(
                    recipient=director,
                    notification_type=notification_type,
                    title=title,
                    message=message,
                    target_url=_director_target_url(notification_type),
                    identity=identity,
                    delivery="supervision",
                )
            )

    def _emit_company_fyi(notification_type: str, title: str, message: str):
        if company_fyi:
            identity = _identity_for_type(notification_type, assignment)
            specs.append(
                NotificationSpec(
                    recipient=company_fyi,
                    notification_type=notification_type,
                    title=title,
                    message=message,
                    target_url=company_url,
                    identity=identity,
                    delivery="fyi",
                )
            )

    missing_count = count_missing_expected_days(assignment)
    if student and missing_count > 0:
        specs.append(
            NotificationSpec(
                recipient=student,
                notification_type=NotificationType.MISSING_DAILY_LOGS,
                title="Sumários diários em falta",
                message=f"Tem {missing_count} sumário(s) diário(s) de estágio em falta.",
                target_url=student_url,
                identity=notification_identities.missing_daily_logs(assignment),
            )
        )

    pending_exception_count = InternshipExpectedDayException.objects.filter(
        expected_day__assignment=assignment,
        status=InternshipExpectedDayException.STATUS_PENDING,
    ).count()
    if pending_exception_count > 0:
        if student:
            specs.append(
                NotificationSpec(
                    recipient=student,
                    notification_type=NotificationType.PENDING_EXCEPTION,
                    title="Justificações pendentes",
                    message=f"Tem {pending_exception_count} justificação(ões) pendente(s) de validação.",
                    target_url=student_url,
                    identity=notification_identities.pending_exception(assignment),
                )
            )
        _emit_actionable(
            NotificationType.PENDING_EXCEPTION,
            title="Justificações pendentes",
            message=f"Existem {pending_exception_count} justificação(ões) pendente(s) nesta atribuição.",
        )
        _emit_supervision(
            NotificationType.PENDING_EXCEPTION,
            title="Justificações comunicadas (supervisão)",
            message=f"Foi comunicada uma exceção no estágio. Existem {pending_exception_count} justificação(ões) pendente(s).",
        )
        _emit_company_fyi(
            NotificationType.PENDING_EXCEPTION,
            title="Exceção comunicada no estágio",
            message=f"Foi comunicada uma exceção no estágio para acompanhamento. Existem {pending_exception_count} justificação(ões) pendente(s).",
        )

    documents = _documents_item(checklist) or {}
    missing_documents_count = int(documents.get("missing_required_count") or 0)
    if missing_documents_count > 0:
        if student:
            specs.append(
                NotificationSpec(
                    recipient=student,
                    notification_type=NotificationType.REQUIRED_DOCUMENT_MISSING,
                    title="Documentos obrigatórios em falta",
                    message=f"Faltam {missing_documents_count} documento(s) obrigatório(s) validado(s).",
                    target_url=student_url,
                    identity=notification_identities.required_document_missing(assignment),
                )
            )
        _emit_actionable(
            NotificationType.REQUIRED_DOCUMENT_MISSING,
            title="Documentos obrigatórios em falta",
            message=f"A atribuição tem {missing_documents_count} documento(s) obrigatório(s) por validar.",
        )
        _emit_supervision(
            NotificationType.REQUIRED_DOCUMENT_MISSING,
            title="Documentos em falta (supervisão)",
            message=f"A atribuição tem {missing_documents_count} documento(s) obrigatório(s) em falta para acompanhamento.",
        )
        _emit_company_fyi(
            NotificationType.REQUIRED_DOCUMENT_MISSING,
            title="Documentos obrigatórios em falta",
            message=f"A atribuição tem {missing_documents_count} documento(s) obrigatório(s) em falta para acompanhamento.",
        )

    submitted_daily_logs_count = InternshipDailyLogEntry.objects.filter(
        assignment=assignment,
        status=InternshipDailyLogEntry.STATUS_SUBMITTED,
    ).count()
    if submitted_daily_logs_count > 0:
        _emit_actionable(
            NotificationType.PENDING_DAILY_LOG_REVIEW,
            title="Sumários pendentes de revisão",
            message=f"Existem {submitted_daily_logs_count} sumário(s) diário(s) submetido(s) para rever.",
        )
        _emit_supervision(
            NotificationType.PENDING_DAILY_LOG_REVIEW,
            title="Sumários submetidos (supervisão)",
            message=f"Foi submetido um registo diário para acompanhamento. Existem {submitted_daily_logs_count} sumário(s) diário(s) submetido(s).",
        )
        _emit_company_fyi(
            NotificationType.PENDING_DAILY_LOG_REVIEW,
            title="Registo diário submetido",
            message=f"Foi submetido um registo diário para acompanhamento. Existem {submitted_daily_logs_count} sumário(s) diário(s) submetido(s).",
        )

    if checklist["can_complete_now"]:
        _emit_actionable(
            NotificationType.READY_TO_COMPLETE,
            title="Estágio pronto para conclusão",
            message="A atribuição não tem pendências bloqueantes e pode ser concluída.",
        )
        _emit_supervision(
            NotificationType.READY_TO_COMPLETE,
            title="Estágio pronto para conclusão (supervisão)",
            message="A atribuição não tem pendências bloqueantes e está pronta para acompanhamento de conclusão.",
        )
        _emit_company_fyi(
            NotificationType.READY_TO_COMPLETE,
            title="Estágio pronto para conclusão",
            message="A atribuição não tem pendências bloqueantes e está pronta para acompanhamento de conclusão.",
        )

    for director in directors:
        for notification_type in (
            NotificationType.PENDING_DAILY_LOG_REVIEW,
            NotificationType.PENDING_EXCEPTION,
        ):
            mark_unread_notifications_read(
                recipients=[director],
                notification_type=notification_type,
                link=director_url,
                metadata={"assignment_id": str(assignment.id)},
            )

    results = [_upsert_unread_notification(spec) for spec in specs]

    active_keys = {
        (spec.recipient.id, spec.notification_type, spec.target_url, spec.identity.metadata.get("assignment_id"))
        for spec in specs
    }
    cleanup_targets: list[tuple[User, str, str]] = [
        (student, notification_type, student_url)
        for notification_type in _managed_notification_types()
    ]
    cleanup_targets.extend(
        (director, notification_type, _director_target_url(notification_type))
        for director in directors
        for notification_type in _managed_notification_types()
    )
    if tutor:
        cleanup_targets.extend(
            (tutor, notification_type, tutor_url)
            for notification_type in _managed_notification_types()
        )
    if company_fyi:
        cleanup_targets.extend(
            (company_fyi, notification_type, company_url)
            for notification_type in _managed_notification_types()
        )
    for recipient, notification_type, target_url in cleanup_targets:
        identity = _identity_for_type(notification_type, assignment)
        active_key = (
            recipient.id,
            notification_type,
            target_url,
            identity.metadata.get("assignment_id"),
        )
        if active_key in active_keys:
            continue
        updated = mark_unread_notifications_read(
            recipients=[recipient],
            notification_type=notification_type,
            link=target_url,
            metadata=identity.metadata,
        )
        if updated == 0 and notification_type == NotificationType.INTERNSHIP_DAILY_LOG_MISSING:
            mark_unread_notifications_read(
                recipients=[recipient],
                notification_type=notification_type,
                link=target_url,
            )
    return [notification for notification, _created in results]
