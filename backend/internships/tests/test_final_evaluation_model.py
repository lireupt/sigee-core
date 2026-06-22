from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError

from internships.models import (
    FinalEvaluationPolicy,
    Internship,
    InternshipAssignment,
    InternshipFinalEvaluation,
)
from users.models import CompanyProfile, Course, SchoolYear, StudentEnrollment, StudentProfile, User


def _mk_school_year(code: str = "2025/2026") -> SchoolYear:
    start = int(code.split("/")[0])
    return SchoolYear.objects.create(
        code=code,
        starts_on=date(start, 9, 1),
        ends_on=date(start + 1, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )


def _mk_company(email: str = "company@company.com", nif: str = "123456789") -> CompanyProfile:
    user = User.objects.create_user(username=email.split("@")[0], email=email, role="company", password="pass")
    return CompanyProfile.objects.create(
        user=user,
        nif=nif,
        legal_name="ACME",
        company_email=email,
        contact_name="Contact",
        contact_email="contact@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )


def _mk_assignment(*, status=InternshipAssignment.STATUS_COMPLETED):
    year = _mk_school_year(code=f"2025/202{SchoolYear.objects.count() + 6}")
    course = Course.objects.create(name="TIS", code=f"TIS-{Course.objects.count() + 1}")
    director = User.objects.create_user(
        username=f"director_{User.objects.count()}",
        email=f"director_{User.objects.count()}@escola.example",
        role="director",
        password="pass",
    )
    student = User.objects.create_user(
        username=f"student_{User.objects.count()}",
        email=f"student_{User.objects.count()}@escola.example",
        role="student",
        password="pass",
    )
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=year,
        course=course,
        required_total_minutes=600,
    )
    company = _mk_company(
        email=f"company_{User.objects.count()}@company.com",
        nif=str(200000000 + User.objects.count()),
    )
    internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=year,
        title="Estágio Final",
        description="Descrição",
        slots=1,
        location="Cidade Exemplo",
        status=Internship.STATUS_COMPLETED if status == InternshipAssignment.STATUS_COMPLETED else Internship.STATUS_ACTIVE,
        start_date=year.starts_on + timedelta(days=15),
        end_date=year.starts_on + timedelta(days=45),
        required_total_minutes=600,
    )
    return InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=status,
    )


def _evaluation_payload(**overrides):
    payload = {
        "tutor_name": "Tutor Empresa",
        "tutor_phone": "912345678",
        "orientador_name": "Prof. Orientador",
        "attendance_punctuality": 10,
        "interpersonal_relationship": 12,
        "integration_company_culture": 13,
        "initiative": 15,
        "technical_domain": 10,
        "rigor_quality": 11,
        "safety_rules": 12,
        "technical_competences": 13,
        "report": 14,
        "observations": "Observações finais.",
    }
    payload.update(overrides)
    return payload


@pytest.mark.django_db
def test_attitudes_average_calculation():
    assignment = _mk_assignment()

    evaluation = InternshipFinalEvaluation.objects.create(
        assignment=assignment,
        **_evaluation_payload(),
    )

    assert evaluation.attitudes_average == Decimal("12.50")


@pytest.mark.django_db
def test_knowledge_capabilities_average_calculation():
    assignment = _mk_assignment()

    evaluation = InternshipFinalEvaluation.objects.create(
        assignment=assignment,
        **_evaluation_payload(),
    )

    assert evaluation.knowledge_capabilities_average == Decimal("12.00")


@pytest.mark.django_db
def test_final_grade_calculation():
    assignment = _mk_assignment()

    evaluation = InternshipFinalEvaluation.objects.create(
        assignment=assignment,
        **_evaluation_payload(),
    )

    assert evaluation.final_grade == Decimal("12.20")


@pytest.mark.django_db
def test_rounding_strategy_is_deterministic_and_half_up():
    assignment = _mk_assignment()
    evaluation = InternshipFinalEvaluation(
        assignment=assignment,
        **_evaluation_payload(),
    )

    assert evaluation._quantize_grade(Decimal("12.345")) == Decimal("12.35")
    assert evaluation._quantize_grade(Decimal("12.344")) == Decimal("12.34")
    assert evaluation.calculate_final_grade(
        attitudes_average=Decimal("12.34"),
        knowledge_capabilities_average=Decimal("12.35"),
    ) == Decimal("12.35")


@pytest.mark.django_db
def test_invalid_score_values_are_rejected():
    assignment = _mk_assignment()

    with pytest.raises(ValidationError) as exc:
        InternshipFinalEvaluation.objects.create(
            assignment=assignment,
            **_evaluation_payload(attendance_punctuality=21, report=-1),
        )

    assert "attendance_punctuality" in exc.value.message_dict
    assert "report" in exc.value.message_dict


@pytest.mark.django_db
def test_duplicate_evaluation_for_same_assignment_is_rejected():
    assignment = _mk_assignment()
    InternshipFinalEvaluation.objects.create(
        assignment=assignment,
        **_evaluation_payload(),
    )

    with pytest.raises(ValidationError) as exc:
        InternshipFinalEvaluation.objects.create(
            assignment=assignment,
            **_evaluation_payload(tutor_name="Outro Tutor"),
        )

    assert "assignment" in exc.value.message_dict


@pytest.mark.django_db
def test_evaluation_blocked_for_non_completed_assignment():
    assignment = _mk_assignment(status=InternshipAssignment.STATUS_ACCEPTED)

    with pytest.raises(ValidationError) as exc:
        InternshipFinalEvaluation.objects.create(
            assignment=assignment,
            **_evaluation_payload(),
        )

    assert exc.value.message_dict == {
        "assignment": ["A avaliação final só pode existir para atribuições concluídas."]
    }


@pytest.mark.django_db
def test_final_evaluation_uses_active_policy_snapshot_on_create():
    assignment = _mk_assignment()
    actor = User.objects.create_user(
        username="sup_policy_snapshot",
        email="sup_policy_snapshot@escola.example",
        role="super_director",
        password="pass",
    )
    policy = FinalEvaluationPolicy.objects.create(
        school_year=assignment.enrollment.school_year,
        course=assignment.internship.course,
        attitudes_weight=Decimal("0.2500"),
        knowledge_capabilities_weight=Decimal("0.7500"),
        created_by=actor,
        updated_by=actor,
    )

    evaluation = InternshipFinalEvaluation.objects.create(
        assignment=assignment,
        **_evaluation_payload(),
    )

    assert evaluation.policy == policy
    assert evaluation.attitudes_weight_used == Decimal("0.2500")
    assert evaluation.knowledge_capabilities_weight_used == Decimal("0.7500")
    assert evaluation.final_grade == Decimal("12.13")


@pytest.mark.django_db
def test_final_evaluation_snapshot_does_not_change_when_policy_is_edited_later():
    assignment = _mk_assignment()
    actor = User.objects.create_user(
        username="sup_policy_freeze",
        email="sup_policy_freeze@escola.example",
        role="super_director",
        password="pass",
    )
    policy = FinalEvaluationPolicy.objects.create(
        school_year=assignment.enrollment.school_year,
        course=assignment.internship.course,
        attitudes_weight=Decimal("0.2500"),
        knowledge_capabilities_weight=Decimal("0.7500"),
        created_by=actor,
        updated_by=actor,
    )
    evaluation = InternshipFinalEvaluation.objects.create(
        assignment=assignment,
        **_evaluation_payload(),
    )

    policy.attitudes_weight = Decimal("0.5000")
    policy.knowledge_capabilities_weight = Decimal("0.5000")
    policy.updated_by = actor
    policy.save()
    evaluation.refresh_from_db()

    assert evaluation.attitudes_weight_used == Decimal("0.2500")
    assert evaluation.knowledge_capabilities_weight_used == Decimal("0.7500")
    assert evaluation.final_grade == Decimal("12.13")


@pytest.mark.django_db
def test_final_evaluation_keeps_compatibility_fallback_when_no_policy_exists():
    assignment = _mk_assignment()

    evaluation = InternshipFinalEvaluation.objects.create(
        assignment=assignment,
        **_evaluation_payload(),
    )

    assert evaluation.policy is None
    assert evaluation.attitudes_weight_used == Decimal("0.4000")
    assert evaluation.knowledge_capabilities_weight_used == Decimal("0.6000")
    assert evaluation.final_grade == Decimal("12.20")
