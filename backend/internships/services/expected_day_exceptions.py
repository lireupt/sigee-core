from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from internships.services.assignment_closure import ensure_assignment_not_closed
from internships.models import InternshipDailyLogEntry, InternshipExpectedDayException, InternshipExpectedLogDay


def _validate_compensation_payload(expected_day, data):
    requires_compensation = bool(data.get("requires_compensation", False))
    compensation_date = data.get("compensation_date")
    if not requires_compensation:
        return False, None

    if data["exception_type"] != InternshipExpectedDayException.TYPE_NON_REQUIRED:
        raise ValidationError({"requires_compensation": "A compensação só está disponível para folgas/dispensas."})
    if compensation_date is None:
        raise ValidationError({"compensation_date": "Indique a data de compensação."})
    if compensation_date <= expected_day.expected_date:
        raise ValidationError({"compensation_date": "A compensação deve ocorrer depois do dia dispensado."})

    internship = expected_day.assignment.internship
    start = internship.final_start_date or internship.start_date
    end = internship.final_end_date or internship.end_date
    if start and compensation_date < start:
        raise ValidationError({"compensation_date": "A data de compensação está fora do período do estágio."})
    if end and compensation_date > end:
        raise ValidationError({"compensation_date": "A data de compensação está fora do período do estágio."})

    duplicate = (
        InternshipExpectedLogDay.objects.filter(
            assignment=expected_day.assignment,
            expected_date=compensation_date,
        )
        .exclude(pk=expected_day.pk)
        .exists()
    )
    if duplicate:
        raise ValidationError({"compensation_date": "Já existe um dia esperado para esta data."})

    return True, compensation_date


def validate_expected_day_allows_daily_log(expected_day):
    exception = getattr(expected_day, "exception", None)
    if exception is None:
        return

    if exception.status in {
        InternshipExpectedDayException.STATUS_PENDING,
        InternshipExpectedDayException.STATUS_APPROVED,
    }:
        raise ValidationError(
            {"detail": "Este dia esperado já tem uma exceção pendente ou aprovada e não permite registo diário."}
        )


@transaction.atomic
def create_or_update_expected_day_exception(expected_day, user, data):
    assignment = expected_day.assignment
    ensure_assignment_not_closed(assignment)
    if expected_day.expected_date > timezone.localdate():
        raise ValidationError({"detail": "Este dia ainda não está disponível para registo."})
    owner = getattr(getattr(getattr(assignment, "enrollment", None), "student_profile", None), "user", None)
    if owner_id := getattr(owner, "id", None):
        if owner_id != getattr(user, "id", None):
            raise PermissionDenied("Sem permissões para este dia esperado.")
    else:
        raise PermissionDenied("Sem permissões para este dia esperado.")

    has_blocking_daily_log = assignment.daily_log.entries.filter(
        entry_date=expected_day.expected_date,
        status__in=[
            InternshipDailyLogEntry.STATUS_SUBMITTED,
            InternshipDailyLogEntry.STATUS_APPROVED,
        ],
    ).exists()
    if has_blocking_daily_log:
        raise ValidationError(
            {"detail": "Já existe um registo diário submetido ou aprovado para esta data."}
        )

    exception = getattr(expected_day, "exception", None)
    if exception is not None and exception.status == InternshipExpectedDayException.STATUS_APPROVED:
        raise ValidationError({"detail": "A exceção deste dia já foi aprovada e não pode ser alterada."})

    requires_compensation, compensation_date = _validate_compensation_payload(expected_day, data)

    payload = {
        "exception_type": data["exception_type"],
        "reason_code": data["reason_code"],
        "student_note": data.get("student_note") or "",
        "requires_compensation": requires_compensation,
        "compensation_date": compensation_date,
        "submitted_by": user,
    }

    if exception is None:
        exception = InternshipExpectedDayException.objects.create(
            expected_day=expected_day,
            status=InternshipExpectedDayException.STATUS_PENDING,
            **payload,
        )
        return exception

    if exception.status not in {
        InternshipExpectedDayException.STATUS_PENDING,
        InternshipExpectedDayException.STATUS_REJECTED,
    }:
        raise ValidationError({"detail": "A exceção não pode ser alterada no estado atual."})

    exception.exception_type = payload["exception_type"]
    exception.reason_code = payload["reason_code"]
    exception.student_note = payload["student_note"]
    exception.requires_compensation = payload["requires_compensation"]
    exception.compensation_date = payload["compensation_date"]
    exception.submitted_by = user
    exception.status = InternshipExpectedDayException.STATUS_PENDING
    exception.reviewed_by = None
    exception.reviewed_at = None
    exception.director_decision_note = ""
    exception.save(
        update_fields=[
            "exception_type",
            "reason_code",
            "student_note",
            "requires_compensation",
            "compensation_date",
            "submitted_by",
            "status",
            "reviewed_by",
            "reviewed_at",
            "director_decision_note",
        ]
    )
    return exception
