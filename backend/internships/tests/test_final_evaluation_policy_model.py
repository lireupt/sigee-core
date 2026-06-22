from datetime import date
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError

from internships.models import FinalEvaluationPolicy
from users.models import Course, SchoolYear, User


def _mk_school_year(code: str = "2025/2026") -> SchoolYear:
    start = int(code.split("/")[0])
    return SchoolYear.objects.create(
        code=code,
        starts_on=date(start, 9, 1),
        ends_on=date(start + 1, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )


def _mk_super_director() -> User:
    return User.objects.create_user(
        username=f"sup_{User.objects.count()}",
        email=f"sup_{User.objects.count()}@escola.example",
        role="super_director",
        password="pass",
    )


@pytest.mark.django_db
def test_final_evaluation_policy_requires_weights_to_sum_to_one():
    school_year = _mk_school_year()
    course = Course.objects.create(name="TGPSI", code="GPSI")
    actor = _mk_super_director()

    with pytest.raises(ValidationError) as exc:
        FinalEvaluationPolicy.objects.create(
            school_year=school_year,
            course=course,
            attitudes_weight=Decimal("0.3000"),
            knowledge_capabilities_weight=Decimal("0.6000"),
            created_by=actor,
            updated_by=actor,
        )

    assert exc.value.message_dict == {
        "knowledge_capabilities_weight": ["A soma dos pesos tem de ser exatamente 1.0000."]
    }


@pytest.mark.django_db
def test_only_one_active_policy_is_allowed_per_course_and_school_year():
    school_year = _mk_school_year()
    course = Course.objects.create(name="TGPSI", code="GPSI")
    actor = _mk_super_director()

    FinalEvaluationPolicy.objects.create(
        school_year=school_year,
        course=course,
        attitudes_weight=Decimal("0.4000"),
        knowledge_capabilities_weight=Decimal("0.6000"),
        created_by=actor,
        updated_by=actor,
    )

    with pytest.raises(ValidationError) as exc:
        FinalEvaluationPolicy.objects.create(
            school_year=school_year,
            course=course,
            attitudes_weight=Decimal("0.5000"),
            knowledge_capabilities_weight=Decimal("0.5000"),
            created_by=actor,
            updated_by=actor,
        )

    assert exc.value.message_dict == {
        "__all__": ["Constraint “uniq_active_final_evaluation_policy_per_course_year” is violated."]
    }


@pytest.mark.django_db
def test_inactive_policy_can_coexist_with_active_policy_for_same_course_and_school_year():
    school_year = _mk_school_year()
    course = Course.objects.create(name="TGPSI", code="GPSI")
    actor = _mk_super_director()

    FinalEvaluationPolicy.objects.create(
        school_year=school_year,
        course=course,
        attitudes_weight=Decimal("0.4000"),
        knowledge_capabilities_weight=Decimal("0.6000"),
        is_active=False,
        created_by=actor,
        updated_by=actor,
    )

    active = FinalEvaluationPolicy.objects.create(
        school_year=school_year,
        course=course,
        attitudes_weight=Decimal("0.5500"),
        knowledge_capabilities_weight=Decimal("0.4500"),
        created_by=actor,
        updated_by=actor,
    )

    assert active.is_active is True
