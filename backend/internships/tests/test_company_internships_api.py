from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import (
    Internship,
    InternshipAssignment,
    InternshipDailyLog,
    InternshipDailyLogEntry,
    InternshipExpectedDayException,
    InternshipExpectedLogDay,
    InternshipFinalEvaluation,
    TimesheetEntry,
)
from internships.services.expected_days import generate_expected_days_for_assignment
from internships.utils.schedule import replace_internship_schedule_days
from tests.helpers.api_errors import get_error_detail, get_error_fields
from users.models import CompanyCourse, CompanyProfile, Course, Notification, SchoolYear, StudentEnrollment, StudentProfile, User


def _mk_school_year(code, start, end, status_value):
    return SchoolYear.objects.create(code=code, starts_on=start, ends_on=end, status=status_value)


def _mk_company(course, slug):
    user = User.objects.create_user(
        username=f"company_{slug}",
        email=f"{slug}@company.com",
        role="company",
        password="pass",
    )
    company = CompanyProfile.objects.create(
        user=user,
        nif=f"{700000000 + sum(ord(ch) for ch in slug):09d}",
        legal_name=f"Empresa {slug}",
        company_email=f"{slug}@company.com",
        contact_name="Contacto",
        contact_email="contacto@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    CompanyCourse.objects.create(company=company, course=course, is_active=True)
    return user, company


def _mk_student(course, school_year, slug):
    user = User.objects.create_user(
        username=f"student_{slug}",
        email=f"student_{slug}@escola.example",
        role="student",
        password="pass",
        first_name="Ana",
        last_name=slug.title(),
    )
    profile = StudentProfile.objects.create(
        user=user,
        student_number=f"{1000 + len(slug)}",
        course=course,
        curso=course.name,
    )
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=school_year,
        course=course,
        class_group="12A",
        curricular_year=3,
    )
    return user, enrollment


def _mk_internship(company, course, school_year, title):
    return Internship.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        title=title,
        description="Descricao",
        slots=1,
        location="Cidade Exemplo",
        status=Internship.STATUS_ACTIVE,
        start_date=timezone.localdate() - timedelta(days=10),
        end_date=timezone.localdate() + timedelta(days=10),
    )


def _final_evaluation_payload(**overrides):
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
def test_company_internships_list_shows_only_own_active_year_assignments():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    previous = _mk_school_year("2024/2025", date(2024, 9, 1), date(2025, 8, 31), SchoolYear.STATUS_CLOSED)
    course = Course.objects.create(name="TIS", code="TIS")
    company_user, company = _mk_company(course, "own")
    _, other_company = _mk_company(course, "foreign")
    _, active_enrollment = _mk_student(course, active, "active")
    _, previous_enrollment = _mk_student(course, previous, "previous")
    _, foreign_enrollment = _mk_student(course, active, "foreign")

    own_active = InternshipAssignment.objects.create(
        internship=_mk_internship(company, course, active, "Own active"),
        enrollment=active_enrollment,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    InternshipAssignment.objects.create(
        internship=_mk_internship(company, course, previous, "Own previous"),
        enrollment=previous_enrollment,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    InternshipAssignment.objects.create(
        internship=_mk_internship(other_company, course, active, "Foreign active"),
        enrollment=foreign_enrollment,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )

    client = APIClient()
    client.force_authenticate(user=company_user)
    response = client.get("/api/company/internships/")

    assert response.status_code == status.HTTP_200_OK
    ids = {row["id"] for row in response.data["results"]}
    assert ids == {str(own_active.id)}
    row = response.data["results"][0]
    assert row["student_name"]
    assert row["course_name"] == "TIS"
    assert row["class_group"] == "12A"
    assert row["curricular_year"] == 3
    assert row["school_year"] == active.code
    assert row["status"] == InternshipAssignment.STATUS_ACCEPTED
    assert row["internship_status"] == Internship.STATUS_ACTIVE
    assert row["internship_start_date"] is not None
    assert row["internship_end_date"] is not None


@pytest.mark.django_db
def test_company_cannot_access_other_company_internship_detail():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="ENG", code="ENG")
    company_user, _company = _mk_company(course, "owner")
    _, other_company = _mk_company(course, "other")
    _, enrollment = _mk_student(course, active, "detail")
    assignment = InternshipAssignment.objects.create(
        internship=_mk_internship(other_company, course, active, "Other detail"),
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_COMPLETED,
    )
    InternshipFinalEvaluation.objects.create(
        assignment=assignment,
        status=InternshipFinalEvaluation.STATUS_SUBMITTED_BY_COMPANY,
        company_submitted_at=timezone.now(),
        **_final_evaluation_payload(),
    )

    client = APIClient()
    client.force_authenticate(user=company_user)
    response = client.get(f"/api/company/internships/{assignment.id}/")

    assert response.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_company_internship_detail_requires_matching_school_year_context():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    previous = _mk_school_year("2024/2025", date(2024, 9, 1), date(2025, 8, 31), SchoolYear.STATUS_CLOSED)
    course = Course.objects.create(name="ADM", code="ADM")
    company_user, company = _mk_company(course, "multiyear")
    _, active_enrollment = _mk_student(course, active, "company_active")
    _, previous_enrollment = _mk_student(course, previous, "company_previous")

    active_assignment = InternshipAssignment.objects.create(
        internship=_mk_internship(company, course, active, "Own active"),
        enrollment=active_enrollment,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    previous_assignment = InternshipAssignment.objects.create(
        internship=_mk_internship(company, course, previous, "Own previous"),
        enrollment=previous_enrollment,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )

    client = APIClient()
    client.force_authenticate(user=company_user)

    blocked = client.get(f"/api/company/internships/{previous_assignment.id}/")
    assert blocked.status_code == status.HTTP_404_NOT_FOUND

    allowed_previous = client.get(
        f"/api/company/internships/{previous_assignment.id}/",
        {"school_year": previous.code},
    )
    assert allowed_previous.status_code == status.HTTP_200_OK
    assert str(allowed_previous.data["id"]) == str(previous_assignment.id)

    allowed_active = client.get(f"/api/company/internships/{active_assignment.id}/")
    assert allowed_active.status_code == status.HTTP_200_OK
    assert str(allowed_active.data["id"]) == str(active_assignment.id)


@pytest.mark.django_db
def test_company_detail_returns_read_only_timesheet_summary_and_company_cannot_patch_timesheets():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="DES", code="DES")
    company_user, company = _mk_company(course, "timesheet")
    student_user, enrollment = _mk_student(course, active, "timesheet")
    internship = _mk_internship(company, course, active, "Stage timesheet")
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    entry = TimesheetEntry.objects.create(
        internship=internship,
        student=student_user,
        academic_year=active.code,
        date=timezone.localdate() - timedelta(days=1),
        start_time="09:00",
        end_time="12:00",
        break_minutes=0,
        total_minutes=180,
        status=TimesheetEntry.STATUS_APPROVED,
    )

    client = APIClient()
    client.force_authenticate(user=company_user)
    detail = client.get(f"/api/company/internships/{assignment.id}/")
    assert detail.status_code == status.HTTP_200_OK
    assert detail.data["student_profile"]["email"] == student_user.email
    assert detail.data["timesheet_summary"]["entries_count"] == 1
    assert detail.data["timesheet_summary"]["approved_hours"] == 3.0
    assert detail.data["timesheet_entries"][0]["id"] == str(entry.id)
    assert detail.data["final_evaluation_summary"] is None

    patch_response = client.patch(
        f"/api/timesheets/{entry.id}/",
        {"notes": "edited by company"},
        format="json",
    )
    assert patch_response.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_company_detail_returns_daily_log_summary_and_entries_in_read_only_mode():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="INF", code="INF")
    company_user, company = _mk_company(course, "dailylog")
    _student_user, enrollment = _mk_student(course, active, "dailylog")
    internship = _mk_internship(company, course, active, "Stage daily log")
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    daily_log = InternshipDailyLog.ensure_for_assignment(assignment)
    generate_expected_days_for_assignment(assignment, refresh=True)
    entry = InternshipDailyLogEntry.objects.create(
        daily_log=daily_log,
        assignment=assignment,
        entry_date=timezone.localdate() - timedelta(days=1),
        hours=7,
        activities_summary="Apoio técnico e manutenção.",
        observations_by_student="Dia estável.",
        status=InternshipDailyLogEntry.STATUS_APPROVED,
    )

    client = APIClient()
    client.force_authenticate(user=company_user)
    response = client.get(f"/api/company/internships/{assignment.id}/")

    assert response.status_code == status.HTTP_200_OK
    assert response.data["student_profile"]["class_group"] == "12A"
    assert response.data["planning_summary"]["title"] == "Stage daily log"
    assert response.data["planning_summary"]["required_total_minutes"] == internship.required_total_minutes
    assert response.data["daily_log_summary"]["approved_hours"] == 7
    assert "expected_days_count" in response.data["daily_log_summary"]
    assert response.data["daily_log_entries"][0]["id"] == entry.id
    assert response.data["daily_log_entries"][0]["activities_summary"] == "Apoio técnico e manutenção."


@pytest.mark.django_db
def test_company_detail_includes_final_evaluation_summary_when_it_exists():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="FIN", code="FIN")
    company_user, company = _mk_company(course, "final_summary")
    _student_user, enrollment = _mk_student(course, active, "final_summary")
    assignment = InternshipAssignment.objects.create(
        internship=_mk_internship(company, course, active, "Stage final summary"),
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_COMPLETED,
    )
    InternshipFinalEvaluation.objects.create(
        assignment=assignment,
        status=InternshipFinalEvaluation.STATUS_FINALIZED,
        company_submitted_at=timezone.now(),
        finalized_at=timezone.now(),
        **_final_evaluation_payload(),
    )

    client = APIClient()
    client.force_authenticate(user=company_user)
    response = client.get(f"/api/company/internships/{assignment.id}/")

    assert response.status_code == status.HTTP_200_OK
    assert response.data["final_evaluation_summary"] == {
        "status": InternshipFinalEvaluation.STATUS_FINALIZED,
        "final_grade": "12.20",
        "company_submitted_at": response.data["final_evaluation_summary"]["company_submitted_at"],
        "finalized_at": response.data["final_evaluation_summary"]["finalized_at"],
    }


@pytest.mark.django_db
def test_company_detail_expected_days_include_only_reduced_exception_summary():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="MKT", code="MKT")
    company_user, company = _mk_company(course, "expected")
    student_user, enrollment = _mk_student(course, active, "expected")
    internship = _mk_internship(company, course, active, "Stage expected days")
    internship.final_start_date = internship.start_date
    internship.final_end_date = internship.start_date
    internship.final_weekdays = ["mon"]
    internship.final_time_start = "09:00"
    internship.final_time_end = "15:00"
    internship.final_break_minutes = 0
    internship.final_total_minutes = 360
    internship.save(
        update_fields=[
            "final_start_date",
            "final_end_date",
            "final_weekdays",
            "final_time_start",
            "final_time_end",
            "final_break_minutes",
            "final_total_minutes",
            "updated_at",
        ]
    )
    replace_internship_schedule_days(
        internship,
        "final",
        [{"weekday": "mon", "expected_hours": 6, "is_active": True}],
    )
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    daily_log = InternshipDailyLog.ensure_for_assignment(assignment)
    expected_day = InternshipExpectedLogDay.objects.create(
        assignment=assignment,
        daily_log=daily_log,
        expected_date=internship.start_date,
        expected_hours=Decimal("6.0"),
        source_weekday="mon",
    )
    InternshipExpectedLogDay.objects.create(
        assignment=assignment,
        daily_log=daily_log,
        expected_date=internship.start_date + timedelta(days=1),
        expected_hours=Decimal("6.0"),
        source_weekday="tue",
    )
    InternshipExpectedDayException.objects.create(
        expected_day=expected_day,
        exception_type=InternshipExpectedDayException.TYPE_ABSENCE,
        reason_code=InternshipExpectedDayException.REASON_MEDICAL,
        student_note="Informação sensível.",
        director_decision_note="Nota interna.",
        status=InternshipExpectedDayException.STATUS_PENDING,
        submitted_by=student_user,
    )

    client = APIClient()
    client.force_authenticate(user=company_user)
    response = client.get(f"/api/company/internships/{assignment.id}/")

    assert response.status_code == status.HTTP_200_OK
    row = next(item for item in response.data["expected_days"] if item["id"] == expected_day.id)
    assert row["exception"] == {
        "id": str(expected_day.exception.id),
        "exception_type": InternshipExpectedDayException.TYPE_ABSENCE,
        "status": InternshipExpectedDayException.STATUS_PENDING,
        "requires_compensation": False,
        "compensation_date": None,
        "compensation_expected_day": None,
    }
    no_exception_row = next(item for item in response.data["expected_days"] if item["id"] != expected_day.id)
    assert no_exception_row["exception"] is None


@pytest.mark.django_db
def test_company_can_submit_final_evaluation_without_changing_assignment_lifecycle():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="TUR", code="TUR")
    company_user, company = _mk_company(course, "evaluation")
    _, enrollment = _mk_student(course, active, "evaluation")
    assignment = InternshipAssignment.objects.create(
        internship=_mk_internship(company, course, active, "Stage evaluation"),
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_COMPLETED,
    )

    client = APIClient()
    client.force_authenticate(user=company_user)
    response = client.post(
        f"/api/company/internships/{assignment.id}/evaluate/",
        {
            "classification": 18,
            "comment": "Bom desempenho final.",
            "completion_confirmation": True,
        },
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    assignment.refresh_from_db()
    assert assignment.status == InternshipAssignment.STATUS_COMPLETED
    assert assignment.company_classification == 18
    assert assignment.company_evaluation_comment == "Bom desempenho final."
    assert assignment.company_completion_confirmed is True
    assert assignment.company_evaluated_by_id == company_user.id
    assert assignment.company_evaluated_at is not None


@pytest.mark.django_db
def test_company_can_create_draft_final_evaluation_for_completed_assignment():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="TURF", code="TURF")
    company_user, company = _mk_company(course, "final_eval_create")
    _, enrollment = _mk_student(course, active, "final_eval_create")
    assignment = InternshipAssignment.objects.create(
        internship=_mk_internship(company, course, active, "Stage final eval create"),
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_COMPLETED,
    )

    client = APIClient()
    client.force_authenticate(user=company_user)
    response = client.post(
        f"/api/company/internships/{assignment.id}/final-evaluation/",
        _final_evaluation_payload(),
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    evaluation = InternshipFinalEvaluation.objects.get(assignment=assignment)
    assert evaluation.status == InternshipFinalEvaluation.STATUS_DRAFT
    assert response.data["id"] == str(evaluation.id)
    assert response.data["assignment"] == str(assignment.id)
    assert response.data["status"] == InternshipFinalEvaluation.STATUS_DRAFT
    assert response.data["tutor_name"] == "Tutor Empresa"
    assert response.data["attitudes_weight_used"] == "0.4000"
    assert response.data["knowledge_capabilities_weight_used"] == "0.6000"
    assert response.data["attitudes_average"] == "12.50"
    assert response.data["knowledge_capabilities_average"] == "12.00"
    assert response.data["final_grade"] == "12.20"


@pytest.mark.django_db
def test_company_can_update_existing_draft_final_evaluation():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="TURU", code="TURU")
    company_user, company = _mk_company(course, "final_eval_update")
    _, enrollment = _mk_student(course, active, "final_eval_update")
    assignment = InternshipAssignment.objects.create(
        internship=_mk_internship(company, course, active, "Stage final eval update"),
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_COMPLETED,
    )
    evaluation = InternshipFinalEvaluation.objects.create(
        assignment=assignment,
        **_final_evaluation_payload(),
    )

    client = APIClient()
    client.force_authenticate(user=company_user)
    response = client.post(
        f"/api/company/internships/{assignment.id}/final-evaluation/",
        _final_evaluation_payload(
            tutor_name="Tutor Atualizado",
            initiative=18,
            report=19,
            observations="Versão atualizada.",
        ),
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    evaluation.refresh_from_db()
    assert InternshipFinalEvaluation.objects.filter(assignment=assignment).count() == 1
    assert response.data["id"] == str(evaluation.id)
    assert evaluation.tutor_name == "Tutor Atualizado"
    assert evaluation.initiative == 18
    assert evaluation.report == 19
    assert evaluation.observations == "Versão atualizada."


@pytest.mark.django_db
def test_company_cannot_edit_final_evaluation_after_submit_review_or_finalize():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="TURL", code="TURL")
    statuses = [
        InternshipFinalEvaluation.STATUS_SUBMITTED_BY_COMPANY,
        InternshipFinalEvaluation.STATUS_REVIEWED_BY_DIRECTOR,
        InternshipFinalEvaluation.STATUS_FINALIZED,
    ]

    for index, final_status in enumerate(statuses):
        company_user, company = _mk_company(course, f"final_eval_locked_{index}")
        _, enrollment = _mk_student(course, active, f"final_eval_locked_{index}")
        assignment = InternshipAssignment.objects.create(
            internship=_mk_internship(company, course, active, f"Stage locked {index}"),
            enrollment=enrollment,
            status=InternshipAssignment.STATUS_COMPLETED,
        )
        InternshipFinalEvaluation.objects.create(
            assignment=assignment,
            status=final_status,
            **_final_evaluation_payload(),
        )

        client = APIClient()
        client.force_authenticate(user=company_user)
        response = client.post(
            f"/api/company/internships/{assignment.id}/final-evaluation/",
            _final_evaluation_payload(tutor_name="Tentativa bloqueada"),
            format="json",
        )

        assert response.status_code == status.HTTP_409_CONFLICT
        assert get_error_detail(response) == "A avaliação final já não pode ser editada no estado atual."


@pytest.mark.django_db
def test_company_cannot_create_final_evaluation_for_assignment_from_another_company():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="TURO", code="TURO")
    company_user, _company = _mk_company(course, "final_eval_owner")
    _, other_company = _mk_company(course, "final_eval_other")
    _, enrollment = _mk_student(course, active, "final_eval_other")
    assignment = InternshipAssignment.objects.create(
        internship=_mk_internship(other_company, course, active, "Stage foreign final eval"),
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_COMPLETED,
    )

    client = APIClient()
    client.force_authenticate(user=company_user)
    response = client.post(
        f"/api/company/internships/{assignment.id}/final-evaluation/",
        _final_evaluation_payload(),
        format="json",
    )

    assert response.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_company_cannot_create_final_evaluation_for_non_completed_assignment():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="TURN", code="TURN")
    company_user, company = _mk_company(course, "final_eval_non_completed")
    _, enrollment = _mk_student(course, active, "final_eval_non_completed")
    assignment = InternshipAssignment.objects.create(
        internship=_mk_internship(company, course, active, "Stage final eval non completed"),
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )

    client = APIClient()
    client.force_authenticate(user=company_user)
    response = client.post(
        f"/api/company/internships/{assignment.id}/final-evaluation/",
        _final_evaluation_payload(),
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert get_error_fields(response)["assignment"] == [
        "A avaliação final só pode ser criada para atribuições concluídas."
    ]


@pytest.mark.django_db
def test_company_can_submit_existing_draft_final_evaluation():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="TURS", code="TURS")
    company_user, company = _mk_company(course, "final_eval_submit")
    _, enrollment = _mk_student(course, active, "final_eval_submit")
    assignment = InternshipAssignment.objects.create(
        internship=_mk_internship(company, course, active, "Stage final eval submit"),
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_COMPLETED,
    )
    evaluation = InternshipFinalEvaluation.objects.create(
        assignment=assignment,
        **_final_evaluation_payload(),
    )

    client = APIClient()
    client.force_authenticate(user=company_user)
    response = client.post(
        f"/api/company/internships/{assignment.id}/final-evaluation/submit/",
        {},
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    evaluation.refresh_from_db()
    assert response.data["id"] == str(evaluation.id)
    assert response.data["status"] == InternshipFinalEvaluation.STATUS_SUBMITTED_BY_COMPANY
    assert response.data["company_submitted_at"] is not None
    assert response.data["attitudes_average"] == "12.50"
    assert response.data["knowledge_capabilities_average"] == "12.00"
    assert response.data["final_grade"] == "12.20"


@pytest.mark.django_db
def test_submit_sets_status_to_submitted_by_company():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="TURSS", code="TURSS")
    company_user, company = _mk_company(course, "final_eval_submit_status")
    _, enrollment = _mk_student(course, active, "final_eval_submit_status")
    assignment = InternshipAssignment.objects.create(
        internship=_mk_internship(company, course, active, "Stage final eval submit status"),
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_COMPLETED,
    )
    evaluation = InternshipFinalEvaluation.objects.create(
        assignment=assignment,
        **_final_evaluation_payload(),
    )

    client = APIClient()
    client.force_authenticate(user=company_user)
    response = client.post(f"/api/company/internships/{assignment.id}/final-evaluation/submit/", {}, format="json")

    assert response.status_code == status.HTTP_200_OK
    evaluation.refresh_from_db()
    assert evaluation.status == InternshipFinalEvaluation.STATUS_SUBMITTED_BY_COMPANY


@pytest.mark.django_db
def test_submit_final_evaluation_cleans_pending_company_notification():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="TURSC", code="TURSC")
    company_user, company = _mk_company(course, "final_eval_submit_cleanup")
    _, enrollment = _mk_student(course, active, "final_eval_submit_cleanup")
    assignment = InternshipAssignment.objects.create(
        internship=_mk_internship(company, course, active, "Stage final eval submit cleanup"),
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_COMPLETED,
    )
    evaluation = InternshipFinalEvaluation.objects.create(
        assignment=assignment,
        **_final_evaluation_payload(),
    )
    note = Notification.objects.create(
        recipient=company_user,
        type="final_evaluation_pending",
        title="Avaliação final pendente",
        message="A avaliação final do estágio está pendente de submissão.",
        link=f"/company/assignments/{assignment.id}",
    )

    client = APIClient()
    client.force_authenticate(user=company_user)
    response = client.post(f"/api/company/internships/{assignment.id}/final-evaluation/submit/", {}, format="json")

    assert response.status_code == status.HTTP_200_OK
    evaluation.refresh_from_db()
    note.refresh_from_db()
    assert evaluation.status == InternshipFinalEvaluation.STATUS_SUBMITTED_BY_COMPANY
    assert note.is_read is True
    assert note.read_at is not None


@pytest.mark.django_db
def test_submit_sets_company_submitted_at():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="TURST", code="TURST")
    company_user, company = _mk_company(course, "final_eval_submit_timestamp")
    _, enrollment = _mk_student(course, active, "final_eval_submit_timestamp")
    assignment = InternshipAssignment.objects.create(
        internship=_mk_internship(company, course, active, "Stage final eval submit timestamp"),
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_COMPLETED,
    )
    evaluation = InternshipFinalEvaluation.objects.create(
        assignment=assignment,
        **_final_evaluation_payload(),
    )

    client = APIClient()
    client.force_authenticate(user=company_user)
    response = client.post(f"/api/company/internships/{assignment.id}/final-evaluation/submit/", {}, format="json")

    assert response.status_code == status.HTTP_200_OK
    evaluation.refresh_from_db()
    assert evaluation.company_submitted_at is not None


@pytest.mark.django_db
def test_company_cannot_submit_if_final_evaluation_does_not_exist():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="TURSU", code="TURSU")
    company_user, company = _mk_company(course, "final_eval_submit_missing")
    _, enrollment = _mk_student(course, active, "final_eval_submit_missing")
    assignment = InternshipAssignment.objects.create(
        internship=_mk_internship(company, course, active, "Stage final eval submit missing"),
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_COMPLETED,
    )

    client = APIClient()
    client.force_authenticate(user=company_user)
    response = client.post(f"/api/company/internships/{assignment.id}/final-evaluation/submit/", {}, format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert get_error_fields(response)["final_evaluation"] == [
        "Ainda não existe uma avaliação final para esta atribuição."
    ]


@pytest.mark.django_db
def test_company_cannot_submit_if_status_is_not_draft():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="TURSV", code="TURSV")
    company_user, company = _mk_company(course, "final_eval_submit_locked")
    _, enrollment = _mk_student(course, active, "final_eval_submit_locked")
    assignment = InternshipAssignment.objects.create(
        internship=_mk_internship(company, course, active, "Stage final eval submit locked"),
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_COMPLETED,
    )
    InternshipFinalEvaluation.objects.create(
        assignment=assignment,
        status=InternshipFinalEvaluation.STATUS_SUBMITTED_BY_COMPANY,
        **_final_evaluation_payload(),
    )

    client = APIClient()
    client.force_authenticate(user=company_user)
    response = client.post(f"/api/company/internships/{assignment.id}/final-evaluation/submit/", {}, format="json")

    assert response.status_code == status.HTTP_409_CONFLICT
    assert get_error_detail(response) == "A avaliação final só pode ser submetida quando está em rascunho."


@pytest.mark.django_db
def test_company_cannot_submit_if_required_fields_are_missing():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="TURSW", code="TURSW")
    company_user, company = _mk_company(course, "final_eval_submit_incomplete")
    _, enrollment = _mk_student(course, active, "final_eval_submit_incomplete")
    assignment = InternshipAssignment.objects.create(
        internship=_mk_internship(company, course, active, "Stage final eval submit incomplete"),
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_COMPLETED,
    )
    evaluation = InternshipFinalEvaluation.objects.create(
        assignment=assignment,
        tutor_name="Tutor Empresa",
        tutor_phone="912345678",
        orientador_name="",
        attendance_punctuality=10,
        interpersonal_relationship=12,
        integration_company_culture=13,
        initiative=15,
        technical_domain=10,
        rigor_quality=11,
        safety_rules=12,
        technical_competences=13,
        report=14,
        observations="Observações finais.",
    )
    evaluation.orientador_name = ""
    evaluation.save(update_fields=["orientador_name", "attitudes_average", "knowledge_capabilities_average", "final_grade"])

    client = APIClient()
    client.force_authenticate(user=company_user)
    response = client.post(f"/api/company/internships/{assignment.id}/final-evaluation/submit/", {}, format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert get_error_fields(response)["orientador_name"] == ["This field is required before submit."]
    evaluation.refresh_from_db()
    assert evaluation.status == InternshipFinalEvaluation.STATUS_DRAFT
    assert evaluation.company_submitted_at is None


@pytest.mark.django_db
def test_company_cannot_submit_final_evaluation_for_another_company_assignment():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="TURSX", code="TURSX")
    company_user, _company = _mk_company(course, "final_eval_submit_owner")
    _, other_company = _mk_company(course, "final_eval_submit_other")
    _, enrollment = _mk_student(course, active, "final_eval_submit_other")
    assignment = InternshipAssignment.objects.create(
        internship=_mk_internship(other_company, course, active, "Stage foreign submit"),
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_COMPLETED,
    )
    InternshipFinalEvaluation.objects.create(
        assignment=assignment,
        **_final_evaluation_payload(),
    )

    client = APIClient()
    client.force_authenticate(user=company_user)
    response = client.post(f"/api/company/internships/{assignment.id}/final-evaluation/submit/", {}, format="json")

    assert response.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_company_cannot_submit_for_non_completed_assignment():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="TURSY", code="TURSY")
    company_user, company = _mk_company(course, "final_eval_submit_non_completed")
    _, enrollment = _mk_student(course, active, "final_eval_submit_non_completed")
    assignment = InternshipAssignment.objects.create(
        internship=_mk_internship(company, course, active, "Stage submit non completed"),
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_COMPLETED,
    )
    evaluation = InternshipFinalEvaluation.objects.create(
        assignment=assignment,
        **_final_evaluation_payload(),
    )
    assignment.status = InternshipAssignment.STATUS_ACCEPTED
    assignment.save(update_fields=["status"])

    client = APIClient()
    client.force_authenticate(user=company_user)
    response = client.post(f"/api/company/internships/{assignment.id}/final-evaluation/submit/", {}, format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert get_error_fields(response)["assignment"] == [
        "A avaliação final só pode ser submetida para atribuições concluídas."
    ]
    evaluation.refresh_from_db()
    assert evaluation.status == InternshipFinalEvaluation.STATUS_DRAFT


@pytest.mark.django_db
def test_company_can_request_assignment_interruption_with_reason():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="TIS", code="TIS")
    company_user, company = _mk_company(course, "interrupt")
    _, enrollment = _mk_student(course, active, "interrupt")
    assignment = InternshipAssignment.objects.create(
        internship=_mk_internship(company, course, active, "Stage interrupt"),
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )

    client = APIClient()
    client.force_authenticate(user=company_user)
    response = client.post(
        f"/api/company/internships/{assignment.id}/request-interruption/",
        {"reason": "A empresa deixou de ter capacidade de acompanhamento diário."},
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    assignment.refresh_from_db()
    assert assignment.status == InternshipAssignment.STATUS_INTERRUPTION_REQUESTED
    assert assignment.interruption_requested_by_id == company_user.id
    assert assignment.interruption_reason == "A empresa deixou de ter capacidade de acompanhamento diário."
    assert assignment.interruption_requested_at is not None


@pytest.mark.django_db
def test_company_daily_log_entries_action_is_paginated_and_scoped():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="NET", code="NET")
    company_user, company = _mk_company(course, "history")
    _, other_company = _mk_company(course, "history_other")
    _student_user, enrollment = _mk_student(course, active, "history")
    other_student, other_enrollment = _mk_student(course, active, "history_other")

    assignment = InternshipAssignment.objects.create(
        internship=_mk_internship(company, course, active, "Stage history"),
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    assignment.internship.start_date = timezone.localdate() - timedelta(days=30)
    assignment.internship.end_date = timezone.localdate() + timedelta(days=30)
    assignment.internship.save(update_fields=["start_date", "end_date"])
    daily_log = InternshipDailyLog.ensure_for_assignment(assignment)
    for offset in range(12):
        InternshipDailyLogEntry.objects.create(
            daily_log=daily_log,
            assignment=assignment,
            entry_date=timezone.localdate() - timedelta(days=offset + 1),
            hours=7,
            activities_summary=f"Atividade {offset}",
            observations_by_student="Observação",
            status=InternshipDailyLogEntry.STATUS_SUBMITTED if offset % 2 == 0 else InternshipDailyLogEntry.STATUS_APPROVED,
        )

    other_assignment = InternshipAssignment.objects.create(
        internship=_mk_internship(other_company, course, active, "Stage foreign history"),
        enrollment=other_enrollment,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    other_daily_log = InternshipDailyLog.ensure_for_assignment(other_assignment)
    InternshipDailyLogEntry.objects.create(
        daily_log=other_daily_log,
        assignment=other_assignment,
        entry_date=timezone.localdate() - timedelta(days=2),
        hours=6,
        activities_summary="Estrangeiro",
        observations_by_student="Privado",
        status=InternshipDailyLogEntry.STATUS_APPROVED,
    )

    client = APIClient()
    client.force_authenticate(user=company_user)

    response = client.get(
        f"/api/company/internships/{assignment.id}/daily-log-entries/",
        {"page_size": 5, "status": "submitted", "search": "Atividade"},
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.data["count"] == 6
    assert len(response.data["results"]) == 5
    assert all(row["status"] == InternshipDailyLogEntry.STATUS_SUBMITTED for row in response.data["results"])

    blocked = client.get(f"/api/company/internships/{other_assignment.id}/daily-log-entries/")
    assert blocked.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_company_interruption_request_requires_reason():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="TUR", code="TUR")
    company_user, company = _mk_company(course, "interrupt_blank")
    _, enrollment = _mk_student(course, active, "interrupt_blank")
    assignment = InternshipAssignment.objects.create(
        internship=_mk_internship(company, course, active, "Stage interrupt blank"),
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )

    client = APIClient()
    client.force_authenticate(user=company_user)
    response = client.post(
        f"/api/company/internships/{assignment.id}/request-interruption/",
        {"reason": ""},
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assignment.refresh_from_db()
    assert assignment.status == InternshipAssignment.STATUS_ACCEPTED
