from django.db import transaction
from rest_framework.exceptions import ValidationError

from core import audit as domain_audit
from users.models import SchoolYear


def _transition_error(current_status: str, target_status: str) -> ValidationError:
    return ValidationError(
        {"status": f"Transição inválida de '{current_status}' para '{target_status}'."}
    )


def validate_transition(current_status: str, target_status: str) -> None:
    allowed = {
        (SchoolYear.STATUS_PLANNED, SchoolYear.STATUS_ACTIVE),
        (SchoolYear.STATUS_ACTIVE, SchoolYear.STATUS_CLOSED),
    }
    if (current_status, target_status) not in allowed:
        raise _transition_error(current_status, target_status)


@transaction.atomic
def activate_school_year(target: SchoolYear, actor=None) -> SchoolYear:
    locked_target = SchoolYear.objects.select_for_update().get(pk=target.pk)
    if locked_target.status == SchoolYear.STATUS_ACTIVE:
        return locked_target
    validate_transition(locked_target.status, SchoolYear.STATUS_ACTIVE)

    active_years = list(
        SchoolYear.objects.select_for_update()
        .exclude(pk=locked_target.pk)
        .filter(status=SchoolYear.STATUS_ACTIVE)
    )
    for active in active_years:
        previous_status = active.status
        active.status = SchoolYear.STATUS_CLOSED
        active.save(update_fields=["status"])
        domain_audit.log(
            "school_year_closed",
            actor=actor,
            entity=active,
            school_year=active,
            metadata={"from_status": previous_status, "to_status": SchoolYear.STATUS_CLOSED, "source": "api"},
        )

    previous_status = locked_target.status
    locked_target.status = SchoolYear.STATUS_ACTIVE
    locked_target.save(update_fields=["status"])
    domain_audit.log(
        "school_year_activated",
        actor=actor,
        entity=locked_target,
        school_year=locked_target,
        metadata={"from_status": previous_status, "to_status": SchoolYear.STATUS_ACTIVE, "source": "api"},
    )
    return locked_target


@transaction.atomic
def close_school_year(target: SchoolYear, actor=None) -> SchoolYear:
    locked_target = SchoolYear.objects.select_for_update().get(pk=target.pk)
    validate_transition(locked_target.status, SchoolYear.STATUS_CLOSED)
    previous_status = locked_target.status
    locked_target.status = SchoolYear.STATUS_CLOSED
    locked_target.save(update_fields=["status"])
    domain_audit.log(
        "school_year_closed",
        actor=actor,
        entity=locked_target,
        school_year=locked_target,
        metadata={"from_status": previous_status, "to_status": SchoolYear.STATUS_CLOSED, "source": "api"},
    )
    return locked_target


def update_school_year(locked_target: SchoolYear, data: dict) -> SchoolYear:
    if locked_target.status != SchoolYear.STATUS_PLANNED:
        raise ValidationError({"status": "Só é permitido editar anos letivos com estado 'planned'."})
    for field in ("code", "starts_on", "ends_on"):
        if field in data:
            setattr(locked_target, field, data[field])
    locked_target.save()
    return locked_target
