from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from internships.models import InternshipAssignment, InternshipFinalEvaluation


LOCKED_FINAL_EVALUATION_STATUSES = {
    InternshipFinalEvaluation.STATUS_SUBMITTED_BY_COMPANY,
    InternshipFinalEvaluation.STATUS_REVIEWED_BY_DIRECTOR,
    InternshipFinalEvaluation.STATUS_FINALIZED,
}

REQUIRED_SUBMISSION_FIELDS = [
    "tutor_name",
    "orientador_name",
    "attendance_punctuality",
    "interpersonal_relationship",
    "integration_company_culture",
    "initiative",
    "technical_domain",
    "rigor_quality",
    "safety_rules",
    "technical_competences",
    "report",
]


def _ensure_completed_assignment(assignment, *, message):
    if assignment.status != InternshipAssignment.STATUS_COMPLETED:
        raise ValidationError({"assignment": message})


def _get_existing_final_evaluation(assignment):
    try:
        return assignment.final_evaluation
    except InternshipFinalEvaluation.DoesNotExist:
        return None


@transaction.atomic
def upsert_company_final_evaluation(*, assignment, data):
    assignment = InternshipAssignment.objects.select_for_update().get(pk=assignment.pk)
    _ensure_completed_assignment(
        assignment,
        message="A avaliação final só pode ser criada para atribuições concluídas.",
    )

    evaluation = _get_existing_final_evaluation(assignment)
    if evaluation is not None and evaluation.status in LOCKED_FINAL_EVALUATION_STATUSES:
        raise ValueError("A avaliação final já não pode ser editada no estado atual.")

    payload = {
        "tutor_name": data["tutor_name"],
        "tutor_phone": data.get("tutor_phone") or "",
        "orientador_name": data.get("orientador_name") or "",
        "attendance_punctuality": data["attendance_punctuality"],
        "interpersonal_relationship": data["interpersonal_relationship"],
        "integration_company_culture": data["integration_company_culture"],
        "initiative": data["initiative"],
        "technical_domain": data["technical_domain"],
        "rigor_quality": data["rigor_quality"],
        "safety_rules": data["safety_rules"],
        "technical_competences": data["technical_competences"],
        "report": data["report"],
        "observations": data.get("observations") or "",
    }

    try:
        if evaluation is None:
            return InternshipFinalEvaluation.objects.create(
                assignment=assignment,
                status=InternshipFinalEvaluation.STATUS_DRAFT,
                **payload,
            )

        for field, value in payload.items():
            setattr(evaluation, field, value)
        evaluation.save()
        return evaluation
    except DjangoValidationError as exc:
        if hasattr(exc, "message_dict"):
            raise ValidationError(exc.message_dict)
        if hasattr(exc, "messages"):
            raise ValidationError({"non_field_errors": list(exc.messages)})
        raise ValidationError({"non_field_errors": [str(exc)]})


@transaction.atomic
def submit_company_final_evaluation(*, assignment):
    assignment = InternshipAssignment.objects.select_for_update().get(pk=assignment.pk)
    _ensure_completed_assignment(
        assignment,
        message="A avaliação final só pode ser submetida para atribuições concluídas.",
    )

    evaluation = _get_existing_final_evaluation(assignment)
    if evaluation is None:
        raise ValidationError({"final_evaluation": "Ainda não existe uma avaliação final para esta atribuição."})

    if evaluation.status != InternshipFinalEvaluation.STATUS_DRAFT:
        raise ValueError("A avaliação final só pode ser submetida quando está em rascunho.")

    errors = {}
    for field in REQUIRED_SUBMISSION_FIELDS:
        value = getattr(evaluation, field, None)
        if value in (None, ""):
            errors[field] = "This field is required before submit."

    if errors:
        raise ValidationError(errors)

    evaluation.status = InternshipFinalEvaluation.STATUS_SUBMITTED_BY_COMPANY
    evaluation.company_submitted_at = timezone.now()
    try:
        evaluation.save(update_fields=["status", "company_submitted_at", "attitudes_average", "knowledge_capabilities_average", "final_grade"])
    except DjangoValidationError as exc:
        if hasattr(exc, "message_dict"):
            raise ValidationError(exc.message_dict)
        if hasattr(exc, "messages"):
            raise ValidationError({"non_field_errors": list(exc.messages)})
        raise ValidationError({"non_field_errors": [str(exc)]})
    return evaluation


@transaction.atomic
def validate_director_final_evaluation(*, assignment, actor):
    assignment = InternshipAssignment.objects.select_for_update().get(pk=assignment.pk)
    _ensure_completed_assignment(
        assignment,
        message="A avaliação final só pode ser validada para atribuições concluídas.",
    )

    evaluation = _get_existing_final_evaluation(assignment)
    if evaluation is None:
        raise ValidationError({"final_evaluation": "Ainda não existe uma avaliação final para esta atribuição."})

    if evaluation.status != InternshipFinalEvaluation.STATUS_SUBMITTED_BY_COMPANY:
        raise ValueError("A avaliação final só pode ser validada quando foi submetida pela empresa.")

    now = timezone.now()
    evaluation.status = InternshipFinalEvaluation.STATUS_FINALIZED
    evaluation.reviewed_by = actor
    evaluation.reviewed_at = now
    evaluation.finalized_at = now
    try:
        evaluation.save(
            update_fields=[
                "status",
                "reviewed_by",
                "reviewed_at",
                "finalized_at",
                "attitudes_average",
                "knowledge_capabilities_average",
                "final_grade",
            ]
        )
    except DjangoValidationError as exc:
        if hasattr(exc, "message_dict"):
            raise ValidationError(exc.message_dict)
        if hasattr(exc, "messages"):
            raise ValidationError({"non_field_errors": list(exc.messages)})
        raise ValidationError({"non_field_errors": [str(exc)]})
    return evaluation
