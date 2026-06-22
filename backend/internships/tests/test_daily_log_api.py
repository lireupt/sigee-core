from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import (
    Internship,
    InternshipAssignment,
    InternshipDailyLogEntry,
    InternshipDailyLogEvidence,
    InternshipExpectedDayException,
    InternshipExpectedLogDay,
)
from internships.services.expected_day_exception_reviews import review_expected_day_exception
from internships.services.expected_days import generate_expected_days_for_assignment
from internships.utils.schedule import replace_internship_schedule_days
from tests.helpers.api_errors import assert_field_error, get_error_detail
from users.models import CompanyProfile, Course, Notification, SchoolYear, StudentEnrollment, StudentProfile, User
from users.services import notification_identities


def _mk_school_year(code: str = "2025/2026", status_value: str = SchoolYear.STATUS_ACTIVE) -> SchoolYear:
    start = int(code.split("/")[0])
    return SchoolYear.objects.create(
        code=code,
        starts_on=date(start, 9, 1),
        ends_on=date(start + 1, 8, 31),
        status=status_value,
    )


def _mk_company(email: str = "company@company.com", nif: str = "223456789") -> CompanyProfile:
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


def _mk_assignment(slug: str = "base", school_year_status: str = SchoolYear.STATUS_ACTIVE):
    year = _mk_school_year(f"2025/2026-{slug}", status_value=school_year_status)
    course = Course.objects.create(name=f"TIS {slug}", code=f"TDL{slug[:4].upper()}")
    director = User.objects.create_user(
        username=f"dir_dl_{slug}",
        email=f"dir_dl_{slug}@escola.example",
        role="director",
        password="pass",
    )
    student = User.objects.create_user(
        username=f"stud_dl_{slug}",
        email=f"stud_dl_{slug}@escola.example",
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
        email=f"company_{slug}@company.com",
        nif=f"{223450000 + sum(ord(ch) for ch in slug):09d}",
    )
    internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=year,
        title=f"Estágio Diário {slug}",
        description="Descrição",
        slots=1,
        location="Cidade Exemplo",
        status=Internship.STATUS_ACTIVE,
        start_date=year.starts_on + timedelta(days=10),
        end_date=year.starts_on + timedelta(days=40),
        final_start_date=year.starts_on + timedelta(days=10),
        final_end_date=year.starts_on + timedelta(days=12),
        final_weekdays=["thu", "fri", "sat"],
        final_time_start="09:00",
        final_time_end="16:00",
        final_break_minutes=60,
        final_total_minutes=360,
        required_total_minutes=600,
    )
    replace_internship_schedule_days(
        internship,
        "final",
        [
            {"weekday": "thu", "expected_hours": Decimal("6.0"), "is_active": True},
            {"weekday": "fri", "expected_hours": Decimal("6.0"), "is_active": True},
            {"weekday": "sat", "expected_hours": Decimal("6.0"), "is_active": True},
        ],
    )
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    generate_expected_days_for_assignment(assignment, refresh=True)
    return student, director, assignment


@pytest.mark.django_db
def test_student_can_fetch_own_daily_log():
    student, _director, assignment = _mk_assignment()
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=assignment.internship.start_date,
        hours=6,
        activities_summary="Primeiro dia",
        status=InternshipDailyLogEntry.STATUS_SUBMITTED,
    )

    client = APIClient()
    client.force_authenticate(student)
    response = client.get("/api/daily-logs/me/")

    assert response.status_code == status.HTTP_200_OK
    assert str(response.data["assignment"]["id"]) == str(assignment.id)
    assert response.data["assignment"]["internship"]["title"] == "Estágio Diário base"
    assert response.data["submitted_hours"] == 6
    assert len(response.data["entries"]) == 1


@pytest.mark.django_db
def test_student_without_assignment_gets_controlled_pending_placement_state():
    year = _mk_school_year("2025/2026-empty")
    course = Course.objects.create(name="TIS Empty", code="TISE")
    student = User.objects.create_user(
        username="stud_without_assignment",
        email="stud_without_assignment@escola.example",
        role="student",
        password="pass",
    )
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
    StudentEnrollment.objects.create(student_profile=profile, school_year=year, course=course)

    client = APIClient()
    client.force_authenticate(student)
    response = client.get("/api/daily-logs/me/")

    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert response.data["code"] == "student_assignment_pending"
    assert response.data["title"] == "A aguardar colocação em estágio"
    assert "Ainda não existe um estágio atribuído" in response.data["detail"]
    assert "daily_log" not in response.data


@pytest.mark.django_db
def test_student_with_proposed_assignment_gets_controlled_pending_placement_state():
    student, _director, assignment = _mk_assignment("propstate")
    assignment.status = InternshipAssignment.STATUS_PROPOSED
    assignment.save(update_fields=["status"])
    assignment.daily_log.delete()

    client = APIClient()
    client.force_authenticate(student)
    response = client.get("/api/daily-logs/me/")

    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert response.data["code"] == "student_assignment_pending"


@pytest.mark.django_db
def test_student_daily_log_response_includes_feedback_and_evidence_count(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    student, director, assignment = _mk_assignment()
    entry = InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=assignment.internship.start_date,
        hours=6,
        activities_summary="Primeiro dia",
        status=InternshipDailyLogEntry.STATUS_NEEDS_CHANGES,
        director_feedback="Detalhar melhor as tarefas executadas.",
        reviewed_by=director,
    )
    InternshipDailyLogEvidence.objects.create(
        entry=entry,
        file=SimpleUploadedFile("evidencia.jpg", b"\xff\xd8\xff\xe0valid-jpeg", content_type="image/jpeg"),
        file_type=InternshipDailyLogEvidence.FILE_TYPE_IMAGE,
        uploaded_by=student,
    )

    client = APIClient()
    client.force_authenticate(student)
    response = client.get("/api/daily-logs/me/")

    assert response.status_code == status.HTTP_200_OK
    payload = response.data["entries"][0]
    assert payload["director_feedback"] == "Detalhar melhor as tarefas executadas."
    assert payload["has_director_feedback"] is True
    assert payload["evidence_count"] == 1


@pytest.mark.django_db
def test_student_daily_log_expected_day_includes_exception_summary():
    student, director, assignment = _mk_assignment("stdexc")
    expected_day = assignment.expected_log_days.get(expected_date=assignment.internship.start_date)
    InternshipExpectedDayException.objects.create(
        expected_day=expected_day,
        exception_type=InternshipExpectedDayException.TYPE_ABSENCE,
        reason_code=InternshipExpectedDayException.REASON_MEDICAL,
        student_note="Consulta médica.",
        director_decision_note="A aguardar validação.",
        status=InternshipExpectedDayException.STATUS_PENDING,
        submitted_by=student,
        reviewed_by=director,
        reviewed_at=assignment.proposed_at,
    )

    client = APIClient()
    client.force_authenticate(student)
    response = client.get("/api/daily-logs/me/")

    assert response.status_code == status.HTTP_200_OK
    row = next(item for item in response.data["expected_days"] if item["id"] == expected_day.id)
    assert row["exception"]["exception_type"] == InternshipExpectedDayException.TYPE_ABSENCE
    assert row["exception"]["reason_code"] == InternshipExpectedDayException.REASON_MEDICAL
    assert row["exception"]["status"] == InternshipExpectedDayException.STATUS_PENDING
    assert row["exception"]["student_note"] == "Consulta médica."
    assert row["exception"]["director_decision_note"] == "A aguardar validação."
    assert row["exception"]["has_attachments"] is False


@pytest.mark.django_db
def test_student_daily_log_response_hides_future_expected_days():
    student, _director, assignment = _mk_assignment("futurehide")
    expected_day = assignment.expected_log_days.order_by("expected_date").first()
    expected_day.expected_date = timezone.localdate() + timedelta(days=1)
    expected_day.source_weekday = expected_day.expected_date.strftime("%a").lower()[:3]
    expected_day.save(update_fields=["expected_date", "source_weekday", "updated_at"])

    client = APIClient()
    client.force_authenticate(student)
    response = client.get("/api/daily-logs/me/")

    assert response.status_code == status.HTTP_200_OK
    assert all(item["expected_date"] <= timezone.localdate().isoformat() for item in response.data["expected_days"])
    assert expected_day.id not in {item["id"] for item in response.data["expected_days"]}


@pytest.mark.django_db
def test_student_can_create_daily_log_entry_via_api():
    student, _director, assignment = _mk_assignment()

    client = APIClient()
    client.force_authenticate(student)
    response = client.post(
        "/api/daily-log-entries/",
        {
            "entry_date": str(assignment.internship.start_date),
            "hours": 7,
            "activities_summary": "Apoio à operação.",
            "observations_by_student": "Tudo bem.",
            "status": "submitted",
        },
        format="json",
    )

    assert response.status_code == status.HTTP_201_CREATED
    assignment.daily_log.refresh_from_db()
    assert assignment.daily_log.submitted_hours == 7
    assert assignment.daily_log.approved_hours == 0


@pytest.mark.django_db
def test_student_cannot_create_future_daily_log_entry_via_api():
    student, _director, _assignment = _mk_assignment("futentry")

    client = APIClient()
    client.force_authenticate(student)
    response = client.post(
        "/api/daily-log-entries/",
        {
            "entry_date": (timezone.localdate() + timedelta(days=1)).isoformat(),
            "hours": 3,
            "source_type": "extraordinary",
            "extraordinary_reason": "Evento futuro.",
            "activities_summary": "Apoio planeado.",
            "observations_by_student": "",
            "status": "submitted",
        },
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    field_errors = assert_field_error(response, "entry_date")
    assert any("futuros" in item for item in field_errors)


@pytest.mark.django_db
def test_student_can_create_extraordinary_entry_but_it_does_not_count_until_approved():
    student, director, assignment = _mk_assignment("extra")
    entry_date = assignment.internship.start_date + timedelta(days=20)

    client = APIClient()
    client.force_authenticate(student)
    response = client.post(
        "/api/daily-log-entries/",
        {
            "entry_date": entry_date.isoformat(),
            "hours": 3,
            "source_type": "extraordinary",
            "extraordinary_reason": "Apoio a evento solicitado pela empresa.",
            "activities_summary": "Apoio operacional.",
            "observations_by_student": "",
            "status": "submitted",
        },
        format="json",
    )

    assert response.status_code == status.HTTP_201_CREATED
    entry = InternshipDailyLogEntry.objects.get(pk=response.data["id"])
    assert entry.source_type == InternshipDailyLogEntry.SOURCE_EXTRAORDINARY
    assert assignment.daily_log.approved_hours == 0

    entry.status = InternshipDailyLogEntry.STATUS_APPROVED
    entry.reviewed_by = director
    entry.save(update_fields=["status", "reviewed_by", "updated_at"])
    assignment.daily_log.refresh_from_db()
    assert assignment.daily_log.approved_hours == 3


@pytest.mark.django_db
@pytest.mark.parametrize("final_status", [InternshipAssignment.STATUS_COMPLETED, InternshipAssignment.STATUS_CLOSED_EARLY])
def test_student_cannot_create_daily_log_entry_after_formal_assignment_closure(final_status):
    slug = "cc1" if final_status == InternshipAssignment.STATUS_COMPLETED else "cc2"
    student, _director, assignment = _mk_assignment(slug)
    assignment.status = final_status
    assignment.responded_at = assignment.responded_at or assignment.proposed_at
    if final_status == InternshipAssignment.STATUS_CLOSED_EARLY:
        assignment.closed_early_at = assignment.proposed_at
        assignment.closed_early_reason = "Encerramento antecipado."
        assignment.save(update_fields=["status", "responded_at", "closed_early_at", "closed_early_reason"])
    else:
        assignment.save(update_fields=["status", "responded_at"])

    client = APIClient()
    client.force_authenticate(student)
    response = client.post(
        "/api/daily-log-entries/",
        {
            "entry_date": str(assignment.internship.start_date),
            "hours": 7,
            "activities_summary": "Tentativa após fecho.",
            "observations_by_student": "",
            "status": "submitted",
        },
        format="json",
    )

    assert response.status_code == status.HTTP_409_CONFLICT
    assert get_error_detail(response) == "Não é possível alterar o estágio após o seu encerramento formal."


@pytest.mark.django_db
def test_student_cannot_create_daily_log_entry_when_expected_day_exception_is_pending():
    student, _director, assignment = _mk_assignment("pend")
    expected_day = assignment.expected_log_days.get(expected_date=assignment.internship.start_date)
    InternshipExpectedDayException.objects.create(
        expected_day=expected_day,
        exception_type=InternshipExpectedDayException.TYPE_ABSENCE,
        reason_code=InternshipExpectedDayException.REASON_MEDICAL,
        student_note="Consulta",
        status=InternshipExpectedDayException.STATUS_PENDING,
        submitted_by=student,
    )

    client = APIClient()
    client.force_authenticate(student)
    response = client.post(
        "/api/daily-log-entries/",
        {
            "entry_date": str(assignment.internship.start_date),
            "hours": 6,
            "activities_summary": "Tentativa com exceção pendente.",
            "observations_by_student": "",
            "status": "submitted",
        },
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert get_error_detail(response) == "Este dia esperado já tem uma exceção pendente ou aprovada e não permite registo diário."


@pytest.mark.django_db
def test_student_cannot_create_daily_log_entry_when_expected_day_exception_is_approved():
    student, director, assignment = _mk_assignment("appr")
    expected_day = assignment.expected_log_days.get(expected_date=assignment.internship.start_date)
    InternshipExpectedDayException.objects.create(
        expected_day=expected_day,
        exception_type=InternshipExpectedDayException.TYPE_NON_REQUIRED,
        reason_code=InternshipExpectedDayException.REASON_COMPANY,
        student_note="Sem atividade",
        status=InternshipExpectedDayException.STATUS_APPROVED,
        submitted_by=student,
        reviewed_by=director,
        reviewed_at=assignment.proposed_at,
    )

    client = APIClient()
    client.force_authenticate(student)
    response = client.post(
        "/api/daily-log-entries/",
        {
            "entry_date": str(assignment.internship.start_date),
            "hours": 6,
            "activities_summary": "Tentativa com exceção aprovada.",
            "observations_by_student": "",
            "status": "submitted",
        },
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert get_error_detail(response) == "Este dia esperado já tem uma exceção pendente ou aprovada e não permite registo diário."


@pytest.mark.django_db
def test_student_can_create_daily_log_entry_when_expected_day_exception_is_rejected():
    student, director, assignment = _mk_assignment("rej")
    expected_day = assignment.expected_log_days.get(expected_date=assignment.internship.start_date)
    InternshipExpectedDayException.objects.create(
        expected_day=expected_day,
        exception_type=InternshipExpectedDayException.TYPE_ABSENCE,
        reason_code=InternshipExpectedDayException.REASON_PERSONAL,
        student_note="Faltou",
        status=InternshipExpectedDayException.STATUS_REJECTED,
        submitted_by=student,
        reviewed_by=director,
        reviewed_at=assignment.proposed_at,
    )

    client = APIClient()
    client.force_authenticate(student)
    response = client.post(
        "/api/daily-log-entries/",
        {
            "entry_date": str(assignment.internship.start_date),
            "hours": 6,
            "activities_summary": "Dia realizado.",
            "observations_by_student": "",
            "status": "submitted",
        },
        format="json",
    )

    assert response.status_code == status.HTTP_201_CREATED
    assignment.daily_log.refresh_from_db()
    assert assignment.daily_log.submitted_hours == 6


@pytest.mark.django_db
def test_student_create_daily_log_entry_duplicate_date_returns_structured_validation_error():
    student, _director, assignment = _mk_assignment()
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=assignment.internship.start_date,
        hours=4,
        activities_summary="Primeiro registo",
        status=InternshipDailyLogEntry.STATUS_DRAFT,
    )

    client = APIClient()
    client.force_authenticate(student)
    response = client.post(
        "/api/daily-log-entries/",
        {
            "entry_date": str(assignment.internship.start_date),
            "hours": 6,
            "activities_summary": "Registo duplicado",
            "observations_by_student": "",
            "status": "draft",
        },
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    field_errors = assert_field_error(response, "entry_date")
    assert any("Já existe um registo para esta data" in item for item in field_errors)
    assert get_error_detail(response) != "Unexpected error."


@pytest.mark.django_db
def test_student_create_daily_log_entry_cannot_exceed_remaining_assignment_hours():
    student, _director, assignment = _mk_assignment()
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=assignment.internship.start_date,
        hours=4,
        activities_summary="Dia 1",
        status=InternshipDailyLogEntry.STATUS_DRAFT,
    )

    client = APIClient()
    client.force_authenticate(student)
    response = client.post(
        "/api/daily-log-entries/",
        {
            "entry_date": str(assignment.internship.start_date + timedelta(days=1)),
            "hours": 7,
            "activities_summary": "Horas a mais",
            "observations_by_student": "",
            "status": "draft",
        },
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    field_errors = assert_field_error(response, "hours")
    assert any("não podem exceder 6 h" in item for item in field_errors)


@pytest.mark.django_db
def test_student_can_edit_needs_changes_entry_but_not_submitted_entry():
    student, _director, assignment = _mk_assignment()
    entry = InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=assignment.internship.start_date,
        hours=5,
        activities_summary="Rascunho inicial",
        status=InternshipDailyLogEntry.STATUS_NEEDS_CHANGES,
    )

    client = APIClient()
    client.force_authenticate(student)
    update_response = client.patch(
        f"/api/daily-log-entries/{entry.id}/",
        {"hours": 6, "activities_summary": "Versão corrigida"},
        format="json",
    )
    assert update_response.status_code == status.HTTP_200_OK

    entry.status = InternshipDailyLogEntry.STATUS_SUBMITTED
    entry.save()

    blocked_response = client.patch(
        f"/api/daily-log-entries/{entry.id}/",
        {"hours": 8},
        format="json",
    )
    assert blocked_response.status_code == status.HTTP_400_BAD_REQUEST
    assert "status" in blocked_response.data.get("error", {}).get("fields", {})


@pytest.mark.django_db
@pytest.mark.parametrize("final_status", [InternshipAssignment.STATUS_COMPLETED, InternshipAssignment.STATUS_CLOSED_EARLY])
def test_student_cannot_update_daily_log_entry_after_formal_assignment_closure(final_status):
    slug = "cu1" if final_status == InternshipAssignment.STATUS_COMPLETED else "cu2"
    student, _director, assignment = _mk_assignment(slug)
    entry = InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=assignment.internship.start_date,
        hours=5,
        activities_summary="Rascunho inicial",
        status=InternshipDailyLogEntry.STATUS_DRAFT,
    )
    assignment.status = final_status
    assignment.responded_at = assignment.responded_at or assignment.proposed_at
    if final_status == InternshipAssignment.STATUS_CLOSED_EARLY:
        assignment.closed_early_at = assignment.proposed_at
        assignment.closed_early_reason = "Encerramento antecipado."
        assignment.save(update_fields=["status", "responded_at", "closed_early_at", "closed_early_reason"])
    else:
        assignment.save(update_fields=["status", "responded_at"])

    client = APIClient()
    client.force_authenticate(student)
    response = client.patch(
        f"/api/daily-log-entries/{entry.id}/",
        {"activities_summary": "Tentativa após fecho"},
        format="json",
    )

    assert response.status_code == status.HTTP_409_CONFLICT
    assert get_error_detail(response) == "Não é possível alterar o estágio após o seu encerramento formal."


@pytest.mark.django_db
def test_student_cannot_update_daily_log_entry_when_expected_day_exception_is_pending():
    student, _director, assignment = _mk_assignment("ppnd")
    entry = InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=assignment.internship.start_date,
        hours=5,
        activities_summary="Rascunho inicial",
        status=InternshipDailyLogEntry.STATUS_DRAFT,
    )
    expected_day = assignment.expected_log_days.get(expected_date=entry.entry_date)
    InternshipExpectedDayException.objects.create(
        expected_day=expected_day,
        exception_type=InternshipExpectedDayException.TYPE_ABSENCE,
        reason_code=InternshipExpectedDayException.REASON_MEDICAL,
        student_note="Consulta",
        status=InternshipExpectedDayException.STATUS_PENDING,
        submitted_by=student,
    )

    client = APIClient()
    client.force_authenticate(student)
    response = client.patch(
        f"/api/daily-log-entries/{entry.id}/",
        {"activities_summary": "Tentativa de edição"},
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert get_error_detail(response) == "Este dia esperado já tem uma exceção pendente ou aprovada e não permite registo diário."


@pytest.mark.django_db
def test_student_cannot_update_daily_log_entry_when_expected_day_exception_is_approved():
    student, director, assignment = _mk_assignment("papr")
    entry = InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=assignment.internship.start_date,
        hours=5,
        activities_summary="Rascunho inicial",
        status=InternshipDailyLogEntry.STATUS_DRAFT,
    )
    expected_day = assignment.expected_log_days.get(expected_date=entry.entry_date)
    InternshipExpectedDayException.objects.create(
        expected_day=expected_day,
        exception_type=InternshipExpectedDayException.TYPE_NON_REQUIRED,
        reason_code=InternshipExpectedDayException.REASON_COMPANY,
        student_note="Sem atividade",
        status=InternshipExpectedDayException.STATUS_APPROVED,
        submitted_by=student,
        reviewed_by=director,
        reviewed_at=assignment.proposed_at,
    )

    client = APIClient()
    client.force_authenticate(student)
    response = client.patch(
        f"/api/daily-log-entries/{entry.id}/",
        {"activities_summary": "Tentativa de edição"},
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert get_error_detail(response) == "Este dia esperado já tem uma exceção pendente ou aprovada e não permite registo diário."


@pytest.mark.django_db
def test_student_can_create_and_update_expected_day_exception():
    student, _director, assignment = _mk_assignment()
    expected_day = assignment.expected_log_days.get(expected_date=assignment.internship.start_date)

    client = APIClient()
    client.force_authenticate(student)

    create_response = client.post(
        f"/api/student/expected-days/{expected_day.id}/exception/",
        {
            "exception_type": "absence",
            "reason_code": "medical",
            "student_note": "Consulta médica.",
        },
        format="json",
    )

    assert create_response.status_code == status.HTTP_200_OK
    exception = InternshipExpectedDayException.objects.get(expected_day=expected_day)
    assert exception.exception_type == InternshipExpectedDayException.TYPE_ABSENCE
    assert exception.reason_code == InternshipExpectedDayException.REASON_MEDICAL
    assert exception.student_note == "Consulta médica."
    assert exception.status == InternshipExpectedDayException.STATUS_PENDING

    exception.status = InternshipExpectedDayException.STATUS_REJECTED
    exception.reviewed_at = assignment.proposed_at
    exception.save(update_fields=["status", "reviewed_at"])

    update_response = client.post(
        f"/api/student/expected-days/{expected_day.id}/exception/",
        {
            "exception_type": "non_required",
            "reason_code": "company",
            "student_note": "Dia sem atividade na empresa.",
        },
        format="json",
    )

    assert update_response.status_code == status.HTTP_200_OK
    exception.refresh_from_db()
    assert exception.exception_type == InternshipExpectedDayException.TYPE_NON_REQUIRED
    assert exception.reason_code == InternshipExpectedDayException.REASON_COMPANY
    assert exception.student_note == "Dia sem atividade na empresa."
    assert exception.status == InternshipExpectedDayException.STATUS_PENDING
    assert exception.reviewed_at is None


@pytest.mark.django_db
def test_approved_non_required_exception_with_compensation_creates_linked_expected_day():
    student, director, assignment = _mk_assignment("comp")
    assignment.internship.final_end_date = assignment.internship.start_date + timedelta(days=10)
    assignment.internship.end_date = assignment.internship.start_date + timedelta(days=10)
    assignment.internship.save(update_fields=["final_end_date", "end_date"])
    expected_day = assignment.expected_log_days.get(expected_date=assignment.internship.start_date)
    compensation_date = assignment.internship.start_date + timedelta(days=3)

    exception = InternshipExpectedDayException.objects.create(
        expected_day=expected_day,
        exception_type=InternshipExpectedDayException.TYPE_NON_REQUIRED,
        reason_code=InternshipExpectedDayException.REASON_COMPANY,
        student_note="Folga dada pela empresa.",
        requires_compensation=True,
        compensation_date=compensation_date,
        status=InternshipExpectedDayException.STATUS_PENDING,
        submitted_by=student,
    )

    review_expected_day_exception(
        exception=exception,
        user=director,
        decision=InternshipExpectedDayException.STATUS_APPROVED,
        note="Aprovado.",
    )

    expected_day.refresh_from_db()
    exception.refresh_from_db()
    compensation_day = exception.compensation_expected_day
    assert expected_day.status == InternshipExpectedLogDay.STATUS_NOT_REQUIRED
    assert compensation_day is not None
    assert compensation_day.expected_date == compensation_date
    assert compensation_day.source_type == InternshipExpectedLogDay.SOURCE_COMPENSATION
    assert compensation_day.expected_hours == expected_day.expected_hours


@pytest.mark.django_db
def test_resubmitting_rejected_exception_cleans_only_matching_notification():
    student, _director, assignment = _mk_assignment("exc_clean")
    expected_days = list(assignment.expected_log_days.order_by("expected_date")[:2])
    first_day, second_day = expected_days
    first = InternshipExpectedDayException.objects.create(
        expected_day=first_day,
        exception_type=InternshipExpectedDayException.TYPE_ABSENCE,
        reason_code=InternshipExpectedDayException.REASON_MEDICAL,
        student_note="Consulta.",
        status=InternshipExpectedDayException.STATUS_REJECTED,
        submitted_by=student,
    )
    second = InternshipExpectedDayException.objects.create(
        expected_day=second_day,
        exception_type=InternshipExpectedDayException.TYPE_ABSENCE,
        reason_code=InternshipExpectedDayException.REASON_PERSONAL,
        student_note="Assunto pessoal.",
        status=InternshipExpectedDayException.STATUS_REJECTED,
        submitted_by=student,
    )
    matching = Notification.objects.create(
        recipient=student,
        type="exception_rejected",
        title="Justificação rejeitada",
        message="Uma justificação foi rejeitada e precisa de atenção.",
        link="/student/daily-log",
        metadata=notification_identities.exception_rejected(first).metadata,
    )
    other = Notification.objects.create(
        recipient=student,
        type="exception_rejected",
        title="Justificação rejeitada",
        message="Uma justificação foi rejeitada e precisa de atenção.",
        link="/student/daily-log",
        metadata=notification_identities.exception_rejected(second).metadata,
    )

    client = APIClient()
    client.force_authenticate(student)
    response = client.post(
        f"/api/student/expected-days/{first_day.id}/exception/",
        {
            "exception_type": "absence",
            "reason_code": "medical",
            "student_note": "Consulta remarcada.",
        },
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    matching.refresh_from_db()
    other.refresh_from_db()
    assert matching.is_read is True
    assert matching.read_at is not None
    assert other.is_read is False


@pytest.mark.django_db
@pytest.mark.parametrize("final_status", [InternshipAssignment.STATUS_COMPLETED, InternshipAssignment.STATUS_CLOSED_EARLY])
def test_student_cannot_create_or_update_expected_day_exception_after_formal_assignment_closure(final_status):
    slug = "ce1" if final_status == InternshipAssignment.STATUS_COMPLETED else "ce2"
    student, _director, assignment = _mk_assignment(slug)
    expected_day = assignment.expected_log_days.get(expected_date=assignment.internship.start_date)
    assignment.status = final_status
    assignment.responded_at = assignment.responded_at or assignment.proposed_at
    if final_status == InternshipAssignment.STATUS_CLOSED_EARLY:
        assignment.closed_early_at = assignment.proposed_at
        assignment.closed_early_reason = "Encerramento antecipado."
        assignment.save(update_fields=["status", "responded_at", "closed_early_at", "closed_early_reason"])
    else:
        assignment.save(update_fields=["status", "responded_at"])

    client = APIClient()
    client.force_authenticate(student)
    response = client.post(
        f"/api/student/expected-days/{expected_day.id}/exception/",
        {
            "exception_type": "absence",
            "reason_code": "medical",
            "student_note": "Tentativa após fecho.",
        },
        format="json",
    )

    assert response.status_code == status.HTTP_409_CONFLICT
    assert get_error_detail(response) == "Não é possível alterar o estágio após o seu encerramento formal."


@pytest.mark.django_db
def test_student_can_still_read_daily_log_after_formal_assignment_closure():
    student, _director, assignment = _mk_assignment("crd")
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=assignment.internship.start_date,
        hours=6,
        activities_summary="Registo final",
        status=InternshipDailyLogEntry.STATUS_APPROVED,
    )
    assignment.status = InternshipAssignment.STATUS_COMPLETED
    assignment.responded_at = assignment.proposed_at
    assignment.save(update_fields=["status", "responded_at"])

    client = APIClient()
    client.force_authenticate(student)
    response = client.get("/api/daily-logs/me/")

    assert response.status_code == status.HTTP_200_OK
    assert response.data["assignment"]["status"] == InternshipAssignment.STATUS_COMPLETED
    assert len(response.data["entries"]) == 1


@pytest.mark.django_db
def test_student_cannot_create_exception_for_other_students_expected_day():
    student, _director, _assignment = _mk_assignment("owner")
    _other_student, _other_director, other_assignment = _mk_assignment("other", school_year_status=SchoolYear.STATUS_CLOSED)
    expected_day = other_assignment.expected_log_days.get(expected_date=other_assignment.internship.start_date)

    client = APIClient()
    client.force_authenticate(student)
    response = client.post(
        f"/api/student/expected-days/{expected_day.id}/exception/",
        {
            "exception_type": "absence",
            "reason_code": "personal",
        },
        format="json",
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_student_cannot_create_exception_when_daily_log_for_day_is_submitted():
    student, _director, assignment = _mk_assignment()
    expected_day = assignment.expected_log_days.get(expected_date=assignment.internship.start_date)
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=assignment.internship.start_date,
        hours=6,
        activities_summary="Primeiro dia",
        status=InternshipDailyLogEntry.STATUS_SUBMITTED,
    )

    client = APIClient()
    client.force_authenticate(student)
    response = client.post(
        f"/api/student/expected-days/{expected_day.id}/exception/",
        {
            "exception_type": "absence",
            "reason_code": "medical",
        },
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert get_error_detail(response) == "Já existe um registo diário submetido ou aprovado para esta data."


@pytest.mark.django_db
def test_student_cannot_update_approved_expected_day_exception():
    student, _director, assignment = _mk_assignment()
    expected_day = assignment.expected_log_days.get(expected_date=assignment.internship.start_date)
    InternshipExpectedDayException.objects.create(
        expected_day=expected_day,
        exception_type=InternshipExpectedDayException.TYPE_ABSENCE,
        reason_code=InternshipExpectedDayException.REASON_MEDICAL,
        student_note="Original",
        status=InternshipExpectedDayException.STATUS_APPROVED,
        submitted_by=student,
        reviewed_by=_director,
        reviewed_at=assignment.proposed_at,
    )

    client = APIClient()
    client.force_authenticate(student)
    response = client.post(
        f"/api/student/expected-days/{expected_day.id}/exception/",
        {
            "exception_type": "non_required",
            "reason_code": "school",
            "student_note": "Nova tentativa",
        },
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert get_error_detail(response) == "A exceção deste dia já foi aprovada e não pode ser alterada."
