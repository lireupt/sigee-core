from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from internships.services.assignment_closure import ensure_assignment_not_closed
from internships.models import InternshipExpectedDayException, InternshipExpectedLogDay


def _create_compensation_expected_day(exception):
    expected_day = exception.expected_day
    if not exception.requires_compensation:
        return None
    if exception.compensation_expected_day_id:
        return exception.compensation_expected_day
    if exception.compensation_date is None:
        raise ValidationError({"compensation_date": "A exceção não tem data de compensação definida."})
    internship = expected_day.assignment.internship
    start = internship.final_start_date or internship.start_date
    end = internship.final_end_date or internship.end_date
    if start and exception.compensation_date < start:
        raise ValidationError({"compensation_date": "A data de compensação está fora do período do estágio."})
    if end and exception.compensation_date > end:
        raise ValidationError({"compensation_date": "A data de compensação está fora do período do estágio."})

    duplicate = (
        InternshipExpectedLogDay.objects.filter(
            assignment=expected_day.assignment,
            expected_date=exception.compensation_date,
        )
        .exclude(pk=expected_day.pk)
        .first()
    )
    if duplicate is not None:
        raise ValidationError({"compensation_date": "Já existe um dia esperado para esta data."})

    compensation_day = InternshipExpectedLogDay.objects.create(
        assignment=expected_day.assignment,
        daily_log=expected_day.daily_log,
        expected_date=exception.compensation_date,
        expected_hours=expected_day.expected_hours,
        source_weekday=exception.compensation_date.strftime("%a").lower()[:3],
        source_type=InternshipExpectedLogDay.SOURCE_COMPENSATION,
        status=InternshipExpectedLogDay.STATUS_PENDING,
    )
    exception.compensation_expected_day = compensation_day
    exception.save(update_fields=["compensation_expected_day"])
    return compensation_day


@transaction.atomic
def review_expected_day_exception(exception, user, decision, note):
    ensure_assignment_not_closed(exception.expected_day.assignment)

    if exception.status != InternshipExpectedDayException.STATUS_PENDING:
        raise ValidationError({"detail": "Só é possível rever exceções pendentes."})

    exception.status = decision
    exception.director_decision_note = note or ""
    exception.reviewed_by = user
    exception.reviewed_at = timezone.now()
    exception.save(
        update_fields=[
            "status",
            "director_decision_note",
            "reviewed_by",
            "reviewed_at",
        ]
    )

    if decision == InternshipExpectedDayException.STATUS_APPROVED:
        expected_day = exception.expected_day
        expected_day.status = (
            InternshipExpectedLogDay.STATUS_EXCUSED
            if exception.exception_type == InternshipExpectedDayException.TYPE_ABSENCE
            else InternshipExpectedLogDay.STATUS_NOT_REQUIRED
        )
        expected_day.save(update_fields=["status", "updated_at"])
        _create_compensation_expected_day(exception)

    return exception
