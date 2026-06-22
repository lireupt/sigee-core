from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException, ValidationError

from core import audit as domain_audit
from internships.models import Internship, InternshipAssignment
from internships.services.assignment_completion_checklist import (
    COMPLETION_BLOCKED_MESSAGE,
    DOCUMENTS_COMPLETION_BLOCKED_MESSAGE,
    get_completion_checklist_blocking_items,
)
from internships.services.assignment_retention import apply_assignment_retention_expiry
from internships.services.operational_responsibility import sync_assignment_operational_state


class AssignmentLifecycleConflictError(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "Conflict."
    default_code = "conflict"


def transition_assignment_status(*, assignment, actor, target_status, note=None):
    current_status = assignment.status
    allowed = {
        InternshipAssignment.STATUS_PROPOSED: {
            InternshipAssignment.STATUS_ACCEPTED,
            InternshipAssignment.STATUS_DECLINED,
            InternshipAssignment.STATUS_CANCELLED,
        },
        InternshipAssignment.STATUS_ACCEPTED: {
            InternshipAssignment.STATUS_INTERRUPTION_REQUESTED,
            InternshipAssignment.STATUS_COMPLETED,
            InternshipAssignment.STATUS_CANCELLED,
        },
        InternshipAssignment.STATUS_INTERRUPTION_REQUESTED: {
            InternshipAssignment.STATUS_ACCEPTED,
            InternshipAssignment.STATUS_INTERRUPTED,
        },
    }

    if target_status == current_status:
        return assignment

    allowed_targets = allowed.get(current_status, set())
    if target_status not in allowed_targets:
        raise ValidationError(f"Transição inválida de '{current_status}' para '{target_status}'.")

    if assignment.internship.archived_at:
        raise AssignmentLifecycleConflictError("Archived internships cannot change assignment status.")

    if target_status == InternshipAssignment.STATUS_ACCEPTED:
        if assignment.internship.status not in {Internship.STATUS_APPROVED, Internship.STATUS_ACTIVE}:
            raise AssignmentLifecycleConflictError("Internship must be approved before acceptance.")
        existing_active = InternshipAssignment.objects.filter(
            enrollment=assignment.enrollment,
            status=InternshipAssignment.STATUS_ACCEPTED,
            internship__status=Internship.STATUS_ACTIVE,
        ).exclude(pk=assignment.pk)
        if existing_active.exists():
            raise AssignmentLifecycleConflictError("Student already has an active internship assignment.")
        accepted_count = InternshipAssignment.objects.filter(
            internship=assignment.internship,
            status=InternshipAssignment.STATUS_ACCEPTED,
        ).exclude(pk=assignment.pk).count()
        if accepted_count >= assignment.internship.slots:
            raise AssignmentLifecycleConflictError("No slots available for this internship.")

    if target_status == InternshipAssignment.STATUS_COMPLETED:
        checklist, blocking_items = get_completion_checklist_blocking_items(assignment)
        if blocking_items:
            documents_item = next((item for item in blocking_items if item["key"] == "documents"), None)
            raise AssignmentLifecycleConflictError(
                {
                    "detail": (
                        DOCUMENTS_COMPLETION_BLOCKED_MESSAGE
                        if documents_item is not None
                        else COMPLETION_BLOCKED_MESSAGE
                    ),
                    "blocking_items": blocking_items,
                    "can_complete_now": checklist["can_complete_now"],
                }
            )

    if target_status == InternshipAssignment.STATUS_INTERRUPTION_REQUESTED:
        raise ValidationError({"status": "Use o pedido de interrupção da empresa para esta transição."})

    assignment.status = target_status
    assignment.responded_at = timezone.now()
    update_fields = ["status", "responded_at"]
    if target_status == InternshipAssignment.STATUS_COMPLETED:
        apply_assignment_retention_expiry(assignment, save=False)
        update_fields.append("retention_expires_at")
    if current_status == InternshipAssignment.STATUS_INTERRUPTION_REQUESTED and target_status in {
        InternshipAssignment.STATUS_ACCEPTED,
        InternshipAssignment.STATUS_INTERRUPTED,
    }:
        assignment.interruption_decided_at = assignment.responded_at
        assignment.interruption_decided_by = actor
        assignment.interruption_decision_note = note or ""
        update_fields.extend(["interruption_decided_at", "interruption_decided_by", "interruption_decision_note"])
    if note is not None:
        assignment.note = note
        update_fields.append("note")
    assignment.save(update_fields=update_fields)

    event_map = {
        InternshipAssignment.STATUS_ACCEPTED: "proposal_accepted",
        InternshipAssignment.STATUS_INTERRUPTED: "assignment_interrupted",
        InternshipAssignment.STATUS_COMPLETED: "assignment_completed",
        InternshipAssignment.STATUS_DECLINED: "proposal_declined",
        InternshipAssignment.STATUS_CANCELLED: "assignment_cancelled",
    }
    event_name = event_map[target_status]
    if current_status == InternshipAssignment.STATUS_INTERRUPTION_REQUESTED and target_status == InternshipAssignment.STATUS_ACCEPTED:
        event_name = "assignment_interruption_rejected"
    metadata = {"from_status": current_status, "to_status": target_status}
    domain_audit.log(
        event_name,
        actor=actor,
        entity=assignment,
        metadata=metadata,
    )

    if target_status == InternshipAssignment.STATUS_ACCEPTED and assignment.internship.status == Internship.STATUS_APPROVED:
        assignment.internship.mark_active(actor)
        assignment.internship.save()
    elif target_status == InternshipAssignment.STATUS_COMPLETED and assignment.internship.status == Internship.STATUS_ACTIVE:
        remaining_active = InternshipAssignment.objects.filter(
            internship=assignment.internship,
            status=InternshipAssignment.STATUS_ACCEPTED,
        ).exclude(pk=assignment.pk)
        if not remaining_active.exists():
            assignment.internship.mark_completed(actor)
            assignment.internship.save()

    sync_assignment_operational_state(assignment)
    return assignment
