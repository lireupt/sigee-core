from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework.exceptions import ValidationError

from internships.models import FinalEvaluationPolicy, InternshipFinalEvaluation


def get_active_final_evaluation_policy(*, course, school_year):
    if course is None or school_year is None:
        return None
    return (
        FinalEvaluationPolicy.objects.filter(
            course=course,
            school_year=school_year,
            is_active=True,
        )
        .select_related("course", "school_year")
        .first()
    )


def resolve_policy_snapshot_for_assignment(assignment):
    course = getattr(getattr(assignment, "internship", None), "course", None)
    school_year = getattr(getattr(assignment, "enrollment", None), "school_year", None)
    policy = get_active_final_evaluation_policy(course=course, school_year=school_year)
    if policy is None:
        # Compatibility fallback: keep the current default 40/60 split when no
        # scoped policy exists, so the existing company workflow keeps working.
        return (
            None,
            InternshipFinalEvaluation.DEFAULT_ATTITUDES_WEIGHT,
            InternshipFinalEvaluation.DEFAULT_KNOWLEDGE_CAPABILITIES_WEIGHT,
        )

    return (
        policy,
        Decimal(policy.attitudes_weight),
        Decimal(policy.knowledge_capabilities_weight),
    )


def _as_validation_error(exc):
    if hasattr(exc, "message_dict"):
        return ValidationError(exc.message_dict)
    if hasattr(exc, "messages"):
        return ValidationError({"non_field_errors": list(exc.messages)})
    return ValidationError({"non_field_errors": [str(exc)]})


@transaction.atomic
def upsert_final_evaluation_policy(*, course, school_year, data, actor):
    policy = (
        FinalEvaluationPolicy.objects.select_for_update()
        .filter(course=course, school_year=school_year, is_active=True)
        .first()
    )

    payload = {
        "attitudes_weight": data["attitudes_weight"],
        "knowledge_capabilities_weight": data["knowledge_capabilities_weight"],
        "is_active": True,
        "updated_by": actor,
    }

    try:
        if policy is None:
            return FinalEvaluationPolicy.objects.create(
                course=course,
                school_year=school_year,
                created_by=actor,
                **payload,
            )

        for field, value in payload.items():
            setattr(policy, field, value)
        policy.save()
        return policy
    except DjangoValidationError as exc:
        raise _as_validation_error(exc)


@transaction.atomic
def deactivate_final_evaluation_policy(*, course, school_year, actor):
    policy = (
        FinalEvaluationPolicy.objects.select_for_update()
        .filter(course=course, school_year=school_year, is_active=True)
        .first()
    )
    if policy is None:
        raise ValidationError({"final_evaluation_policy": "Não existe uma política ativa para este curso e ano letivo."})

    try:
        policy.is_active = False
        policy.updated_by = actor
        policy.save(update_fields=["is_active", "updated_by", "updated_at"])
    except DjangoValidationError as exc:
        raise _as_validation_error(exc)
    return policy
