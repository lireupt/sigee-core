from __future__ import annotations

from django.db import transaction
from rest_framework.exceptions import ValidationError

from core import audit as domain_audit
from internships.models import AssignmentOperationalResponsibilityHistory, InternshipAssignment
from internships.services.assignment_notifications import (
    cleanup_assignment_notifications_for_user,
    sync_assignment_notifications,
)
from users.models import CompanyTutor
from users.services.notification_targets import (
    company_assignment_url,
    director_assignment_url,
    tutor_assignment_url,
)
from users.services.notification_types import NotificationType
from users.services.notifications import (
    assignment_operational_director_users,
    create_notifications,
    mark_unread_notifications_read,
)
from users.services import notification_identities


OPERATIONAL_FALLBACK_STATUSES = (
    InternshipAssignment.STATUS_PROPOSED,
    InternshipAssignment.STATUS_ACCEPTED,
    InternshipAssignment.STATUS_INTERRUPTION_REQUESTED,
)

RESPONSIBILITY_NOTIFICATION_TYPES = (
    NotificationType.TUTOR_ASSIGNED,
    NotificationType.TUTOR_REASSIGNED,
    NotificationType.TUTOR_REMOVED,
    NotificationType.ASSIGNMENT_NEEDS_REASSIGNMENT,
    NotificationType.TUTOR_DEACTIVATED_FALLBACK,
    NotificationType.ASSIGNMENT_ORPHANED,
)


def assignment_requires_operational_reassignment(assignment: InternshipAssignment) -> bool:
    return (
        assignment.status in InternshipAssignment.ACTIVE_STATES
        and getattr(assignment.internship.company, "uses_tutors", False)
        and assignment.company_tutor_id is None
        and assignment.assignment_operational_state
        in {
            InternshipAssignment.OPERATIONAL_NEEDS_REASSIGNMENT,
            InternshipAssignment.OPERATIONAL_ORPHANED,
        }
    )


def _assignment_company(assignment: InternshipAssignment):
    return getattr(getattr(assignment, "internship", None), "company", None)


def _is_operationally_active(assignment: InternshipAssignment) -> bool:
    return getattr(assignment, "status", None) in InternshipAssignment.ACTIVE_STATES


def _company_tutor_profile_for_user(user):
    if user is None:
        return None
    try:
        return user.company_tutor
    except CompanyTutor.DoesNotExist:
        return None


def _valid_operational_tutor_for_assignment(assignment: InternshipAssignment):
    tutor_user = getattr(assignment, "company_tutor", None)
    if tutor_user is None:
        return None
    profile = _company_tutor_profile_for_user(tutor_user)
    company = _assignment_company(assignment)
    if (
        profile
        and company is not None
        and profile.company_id == company.id
        and profile.is_active
        and getattr(tutor_user, "role", None) == "company_tutor"
    ):
        return profile
    return None


def _validate_company_tutor(assignment: InternshipAssignment, tutor):
    if not isinstance(tutor, CompanyTutor):
        raise ValidationError({"company_tutor": "Tutor inválido."})
    company = _assignment_company(assignment)
    if company is None:
        raise ValidationError({"company_tutor": "Empresa do estágio não encontrada."})
    if tutor.company_id != company.id:
        raise ValidationError({"company_tutor": "O tutor não pertence à empresa."})
    if not tutor.is_active:
        raise ValidationError({"company_tutor": "O tutor está inativo."})
    if getattr(tutor.user, "role", None) != "company_tutor":
        raise ValidationError({"company_tutor": "Tutor com role inválido."})
    return tutor


def sync_assignment_operational_state(assignment: InternshipAssignment, *, save=True):
    company = _assignment_company(assignment)
    uses_tutors = bool(getattr(company, "uses_tutors", False))
    has_tutor = getattr(assignment, "company_tutor_id", None) is not None
    valid_tutor = _valid_operational_tutor_for_assignment(assignment)

    if not uses_tutors:
        state = InternshipAssignment.OPERATIONAL_INSTITUTIONAL_COMPANY
    elif valid_tutor is not None:
        state = InternshipAssignment.OPERATIONAL_ASSIGNED_TO_TUTOR
    elif has_tutor:
        state = InternshipAssignment.OPERATIONAL_ORPHANED
    elif _is_operationally_active(assignment):
        state = InternshipAssignment.OPERATIONAL_NEEDS_REASSIGNMENT
    else:
        state = InternshipAssignment.OPERATIONAL_INSTITUTIONAL_COMPANY

    if assignment.assignment_operational_state != state:
        assignment.assignment_operational_state = state
        if save:
            InternshipAssignment.objects.filter(pk=assignment.pk).update(
                assignment_operational_state=state
            )
    return assignment


def _actor_role(tutor):
    return (
        AssignmentOperationalResponsibilityHistory.ACTOR_COMPANY_TUTOR
        if tutor
        else AssignmentOperationalResponsibilityHistory.ACTOR_COMPANY
    )


def _history(*, assignment, previous_tutor, new_tutor, actor, reason="", note=""):
    return AssignmentOperationalResponsibilityHistory.objects.create(
        assignment=assignment,
        previous_company_tutor=previous_tutor,
        new_company_tutor=new_tutor,
        previous_actor_role=_actor_role(previous_tutor),
        new_actor_role=_actor_role(new_tutor),
        changed_by=actor if getattr(actor, "is_authenticated", False) else None,
        reason=(reason or "").strip(),
        note=(note or "").strip(),
    )


def _audit_change(*, assignment, previous_tutor, new_tutor, actor, history):
    event_type = "tutor_removed"
    if previous_tutor and new_tutor:
        event_type = "tutor_reassigned"
    elif new_tutor:
        event_type = "tutor_assigned"
    metadata = {
        "previous_company_tutor_id": getattr(previous_tutor, "id", None),
        "new_company_tutor_id": getattr(new_tutor, "id", None),
        "previous_actor_role": history.previous_actor_role,
        "new_actor_role": history.new_actor_role,
        "reason": history.reason,
        "note": history.note,
        "history_id": str(history.id),
        "new_state": assignment.assignment_operational_state,
    }
    domain_audit.log(event_type, actor=actor, entity=assignment, metadata=metadata)
    domain_audit.log(
        "operational_responsibility_changed",
        actor=actor,
        entity=assignment,
        metadata=metadata,
    )


def _responsibility_identity(assignment):
    return notification_identities.assignment_operational_identity(assignment)


def _notification_metadata(assignment, **extra):
    return {
        **_responsibility_identity(assignment).metadata,
        **{key: str(value) for key, value in extra.items() if value is not None},
    }


def _create_responsibility_notifications(
    *,
    recipients,
    notification_type,
    title,
    message,
    link,
    assignment,
    actor=None,
    send_email=False,
    email_subject="",
    **metadata,
):
    identity = _responsibility_identity(assignment)
    return create_notifications(
        recipients=recipients,
        notification_type=notification_type,
        title=title,
        message=message,
        link=link,
        email_subject=email_subject,
        actor=actor,
        send_email=send_email,
        dedupe_unread=True,
        metadata=_notification_metadata(assignment, **metadata),
        dedupe_key_fields=identity.dedupe_key_fields,
    )


def _responsibility_directors(assignment):
    return assignment_operational_director_users(assignment)


def _mark_responsibility_notifications_read(*, recipients, assignment, link, notification_types=None):
    updated = 0
    metadata = _responsibility_identity(assignment).metadata
    for notification_type in notification_types or RESPONSIBILITY_NOTIFICATION_TYPES:
        updated += mark_unread_notifications_read(
            recipients=recipients,
            notification_type=notification_type,
            link=link,
            metadata=metadata,
        ) or 0
    return updated


def _clear_reassignment_alerts(assignment):
    company = _assignment_company(assignment)
    company_user = getattr(company, "user", None)
    directors = _responsibility_directors(assignment)
    if company_user:
        _mark_responsibility_notifications_read(
            recipients=[company_user],
            assignment=assignment,
            link=company_assignment_url(assignment),
            notification_types=(
                NotificationType.ASSIGNMENT_NEEDS_REASSIGNMENT,
                NotificationType.ASSIGNMENT_ORPHANED,
            ),
        )
    if directors:
        _mark_responsibility_notifications_read(
            recipients=directors,
            assignment=assignment,
            link=director_assignment_url(assignment),
            notification_types=(
                NotificationType.ASSIGNMENT_NEEDS_REASSIGNMENT,
                NotificationType.ASSIGNMENT_ORPHANED,
            ),
        )


def _clear_tutor_responsibility_notifications(assignment, tutor):
    if not tutor:
        return 0
    updated = cleanup_assignment_notifications_for_user(assignment, tutor)
    updated += _mark_responsibility_notifications_read(
        recipients=[tutor],
        assignment=assignment,
        link=tutor_assignment_url(assignment),
        notification_types=RESPONSIBILITY_NOTIFICATION_TYPES,
    )
    return updated


def _notify_assignment_needs_reassignment(assignment, *, actor):
    if not assignment_requires_operational_reassignment(assignment):
        return
    company = _assignment_company(assignment)
    company_user = getattr(company, "user", None)
    if company_user:
        _create_responsibility_notifications(
            recipients=[company_user],
            notification_type=NotificationType.ASSIGNMENT_NEEDS_REASSIGNMENT,
            title="Estágio sem tutor",
            message=f"O estágio {assignment.internship.title} está sem tutor e requer acompanhamento.",
            link=company_assignment_url(assignment),
            assignment=assignment,
            actor=None,
        )
    directors = _responsibility_directors(assignment)
    if directors:
        _create_responsibility_notifications(
            recipients=directors,
            notification_type=NotificationType.ASSIGNMENT_NEEDS_REASSIGNMENT,
            title="Estágio ativo sem tutor",
            message=f"O estágio {assignment.internship.title} ficou sem tutor operacional.",
            link=director_assignment_url(assignment),
            assignment=assignment,
            actor=actor,
        )


def notify_assignment_needs_reassignment(assignment: InternshipAssignment, *, actor=None):
    _notify_assignment_needs_reassignment(assignment, actor=actor)


def notify_assignment_orphaned(assignment, *, actor=None):
    if assignment.assignment_operational_state != InternshipAssignment.OPERATIONAL_ORPHANED:
        return
    recipients = _responsibility_directors(assignment)
    if not recipients:
        return
    _create_responsibility_notifications(
        recipients=recipients,
        notification_type=NotificationType.ASSIGNMENT_ORPHANED,
        title="Inconsistência na responsabilidade operacional",
        message=f"O estágio {assignment.internship.title} tem tutor operacional inválido.",
        link=director_assignment_url(assignment),
        assignment=assignment,
        actor=actor,
    )


def _notify_tutor_assigned(assignment, *, previous_tutor, actor):
    tutor = assignment.company_tutor
    if not tutor:
        return
    company = _assignment_company(assignment)
    company_name = getattr(company, "legal_name", "") or getattr(company, "trade_name", "") or "a empresa"
    notification_type = NotificationType.TUTOR_REASSIGNED if previous_tutor else NotificationType.TUTOR_ASSIGNED
    _clear_reassignment_alerts(assignment)
    _create_responsibility_notifications(
        recipients=[tutor],
        notification_type=notification_type,
        title="Estágio reatribuído" if previous_tutor else "Estágio atribuído",
        message=(
            f"Foste designado(a) como tutor de um estágio de {company_name}: "
            f"{assignment.internship.title}."
        ),
        link=tutor_assignment_url(assignment),
        assignment=assignment,
        email_subject="Novo estágio atribuído",
        actor=actor,
        send_email=True,
    )
    if previous_tutor and previous_tutor.id != tutor.id:
        _create_responsibility_notifications(
            recipients=[previous_tutor],
            notification_type=NotificationType.TUTOR_REASSIGNED,
            title="Estágio reatribuído",
            message=(
                f"Já não és tutor do estágio {assignment.internship.title}. "
                "A empresa atribuiu outro tutor."
            ),
            link=tutor_assignment_url(assignment),
            assignment=assignment,
            email_subject="Estágio reatribuído",
            actor=actor,
            send_email=True,
        )
    company_user = getattr(company, "user", None)
    if company_user:
        _create_responsibility_notifications(
            recipients=[company_user],
            notification_type=notification_type,
            title="Responsável operacional alterado",
            message=(
                f"O estágio {assignment.internship.title} foi "
                f"{'reatribuído' if previous_tutor else 'delegado'} a {tutor.get_full_name() or tutor.email}."
            ),
            link=company_assignment_url(assignment),
            assignment=assignment,
            actor=None,
            send_email=False,
        )


def _notify_tutor_removed(assignment, *, previous_tutor, actor):
    if not previous_tutor:
        _notify_assignment_needs_reassignment(assignment, actor=actor)
        notify_assignment_orphaned(assignment, actor=actor)
        return
    _create_responsibility_notifications(
        recipients=[previous_tutor],
        notification_type=NotificationType.TUTOR_REMOVED,
        title="Estágio removido",
        message=(
            f"Já não és tutor do estágio {assignment.internship.title}. "
            "A empresa removeu a atribuição."
        ),
        link=tutor_assignment_url(assignment),
        assignment=assignment,
        email_subject="Estágio removido",
        actor=actor,
        send_email=True,
    )
    company = _assignment_company(assignment)
    company_user = getattr(company, "user", None)
    needs_reassignment = assignment_requires_operational_reassignment(assignment)
    if company_user and not needs_reassignment:
        _create_responsibility_notifications(
            recipients=[company_user],
            notification_type=NotificationType.TUTOR_REMOVED,
            title="Operação devolvida à empresa",
            message=f"A empresa voltou a assumir a operação diária do estágio {assignment.internship.title}.",
            link=company_assignment_url(assignment),
            assignment=assignment,
            actor=None,
            send_email=False,
        )
    _notify_assignment_needs_reassignment(assignment, actor=actor)
    notify_assignment_orphaned(assignment, actor=actor)


def _aggregate_identity_for_deactivation(tutor_profile, assignments):
    assignment_ids = ",".join(str(assignment.id) for assignment in assignments)
    return {
        "company_tutor_id": str(tutor_profile.id),
        "tutor_user_id": str(tutor_profile.user_id),
        "company_id": str(tutor_profile.company_id),
        "affected_assignment_ids": assignment_ids,
        "affected_count": str(len(assignments)),
    }


def _notify_tutor_deactivated_fallback(tutor_profile, assignments, *, actor):
    if not assignments:
        return
    first_assignment = assignments[0]
    metadata = _aggregate_identity_for_deactivation(tutor_profile, assignments)
    company_user = getattr(tutor_profile.company, "user", None)
    title = "Tutor desativado com estágios ativos"
    message = (
        f"O tutor {tutor_profile.user.get_full_name() or tutor_profile.user.email} foi desativado. "
        f"{len(assignments)} estágio(s) ativo(s) ficaram sem tutor operacional."
    )
    if company_user:
        create_notifications(
            recipients=[company_user],
            notification_type=NotificationType.TUTOR_DEACTIVATED_FALLBACK,
            title=title,
            message=message,
            link=company_assignment_url(first_assignment),
            actor=None,
            send_email=False,
            dedupe_unread=True,
            metadata=metadata,
            dedupe_key_fields=("company_tutor_id", "affected_assignment_ids"),
        )
    director_recipients = []
    for assignment in assignments:
        director_recipients.extend(_responsibility_directors(assignment))
    if director_recipients:
        create_notifications(
            recipients=director_recipients,
            notification_type=NotificationType.TUTOR_DEACTIVATED_FALLBACK,
            title=title,
            message=message,
            link=director_assignment_url(first_assignment),
            actor=actor,
            send_email=False,
            dedupe_unread=True,
            metadata=metadata,
            dedupe_key_fields=("company_tutor_id", "affected_assignment_ids"),
        )


def _sync_notifications_after_change(assignment, *, previous_tutor=None):
    if previous_tutor:
        _clear_tutor_responsibility_notifications(assignment, previous_tutor)
    if getattr(assignment, "status", None) in InternshipAssignment.ACTIVE_STATES:
        sync_assignment_notifications(assignment)


@transaction.atomic
def assign_tutor(assignment: InternshipAssignment, *, tutor, actor, reason="", note="", notify=True):
    tutor = _validate_company_tutor(assignment, tutor)
    locked = (
        InternshipAssignment.objects.select_for_update(of=("self",))
        .select_related(
            "company_tutor",
            "internship",
            "internship__company",
            "enrollment__school_year",
            "enrollment__course",
        )
        .get(pk=assignment.pk)
    )
    previous_tutor = locked.company_tutor
    if getattr(previous_tutor, "id", None) == tutor.user_id:
        sync_assignment_operational_state(locked)
        return locked

    locked.company_tutor = tutor.user
    sync_assignment_operational_state(locked, save=False)
    InternshipAssignment.objects.filter(pk=locked.pk).update(
        company_tutor_id=tutor.user_id,
        assignment_operational_state=locked.assignment_operational_state,
    )
    history = _history(
        assignment=locked,
        previous_tutor=previous_tutor,
        new_tutor=tutor.user,
        actor=actor,
        reason=reason,
        note=note,
    )
    _audit_change(
        assignment=locked,
        previous_tutor=previous_tutor,
        new_tutor=tutor.user,
        actor=actor,
        history=history,
    )
    if notify:
        _sync_notifications_after_change(locked, previous_tutor=previous_tutor)
        _notify_tutor_assigned(locked, previous_tutor=previous_tutor, actor=actor)
    return locked


def transfer_tutor(
    assignment: InternshipAssignment,
    *,
    new_tutor,
    actor,
    reason="",
    note="",
    notify=True,
):
    return assign_tutor(
        assignment,
        tutor=new_tutor,
        actor=actor,
        reason=reason,
        note=note,
        notify=notify,
    )


@transaction.atomic
def remove_tutor(assignment: InternshipAssignment, *, actor, reason, note="", notify=True):
    if not (reason or "").strip():
        raise ValidationError({"reason": "Motivo obrigatório para remover o tutor."})
    locked = (
        InternshipAssignment.objects.select_for_update(of=("self",))
        .select_related(
            "company_tutor",
            "internship",
            "internship__company",
            "enrollment__school_year",
            "enrollment__course",
        )
        .get(pk=assignment.pk)
    )
    previous_tutor = locked.company_tutor
    if previous_tutor is None:
        sync_assignment_operational_state(locked)
        return locked

    locked.company_tutor = None
    sync_assignment_operational_state(locked, save=False)
    InternshipAssignment.objects.filter(pk=locked.pk).update(
        company_tutor_id=None,
        assignment_operational_state=locked.assignment_operational_state,
    )
    history = _history(
        assignment=locked,
        previous_tutor=previous_tutor,
        new_tutor=None,
        actor=actor,
        reason=reason,
        note=note,
    )
    _audit_change(
        assignment=locked,
        previous_tutor=previous_tutor,
        new_tutor=None,
        actor=actor,
        history=history,
    )
    if notify:
        _sync_notifications_after_change(locked, previous_tutor=previous_tutor)
        _notify_tutor_removed(locked, previous_tutor=previous_tutor, actor=actor)
    return locked


@transaction.atomic
def deactivate_tutor_fallback(tutor_profile, *, actor, reason="", notify=True):
    if not isinstance(tutor_profile, CompanyTutor):
        raise ValidationError({"company_tutor": "Tutor inválido."})
    assignments = list(
        InternshipAssignment.objects.select_related(
            "internship",
            "internship__company",
            "enrollment__school_year",
            "enrollment__course",
        )
        .filter(company_tutor=tutor_profile.user, status__in=OPERATIONAL_FALLBACK_STATUSES)
        .order_by("proposed_at", "id")
    )
    fallback_reason = reason or "Tutor desativado."
    for assignment in assignments:
        updated = remove_tutor(assignment, actor=actor, reason=fallback_reason, notify=False)
        _clear_tutor_responsibility_notifications(updated, tutor_profile.user)
        if notify and getattr(updated, "status", None) in InternshipAssignment.ACTIVE_STATES:
            sync_assignment_notifications(updated)
    if tutor_profile.is_active:
        tutor_profile.is_active = False
        tutor_profile.save(update_fields=["is_active", "updated_at"])
    if notify:
        _notify_tutor_deactivated_fallback(tutor_profile, assignments, actor=actor)
    domain_audit.log(
        "company_tutor_deactivated",
        actor=actor,
        entity=tutor_profile.company,
        metadata={
            "tutor_id": tutor_profile.id,
            "fallback_assignments": len(assignments),
            "reason": fallback_reason,
        },
    )
    return assignments


def reassign_assignment_tutor(
    assignment: InternshipAssignment,
    *,
    new_tutor,
    actor,
    reason="",
    note="",
):
    tutor_profile = _company_tutor_profile_for_user(new_tutor)
    return assign_tutor(assignment, tutor=tutor_profile, actor=actor, reason=reason, note=note)


def fallback_assignment_to_company(assignment: InternshipAssignment, *, actor, reason="", note="", state=None):
    _ = state
    return remove_tutor(
        assignment,
        actor=actor,
        reason=reason or "Responsabilidade devolvida à empresa.",
        note=note,
    )
