"""Phase 4 — tutor as operational reviewer.

Validates:
- tutor approves/rejects daily logs and exceptions on owned assignments;
- tutor cannot operate on assignments belonging to other tutors;
- institutional company account does not gain operational power (read-only stays read-only);
- ``sync_assignment_notifications`` reroutes operational notifications to
  the tutor (actionable) and the company (FYI) when the company has
  ``uses_tutors=True`` and the assignment has a tutor;
- directors continue to receive their notifications regardless of tutor;
- tutor without ``uses_tutors=True`` does NOT trigger rerouting;
- regression for the no-tutor case.
"""

from datetime import timedelta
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
)
from internships.services.assignment_notifications import sync_assignment_notifications
from users.models import (
    CompanyProfile,
    CompanyTutor,
    Course,
    Notification,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    User,
)
from users.services.notification_types import NotificationType


TUTOR_DAILY_LOG_BASE = "/api/tutor/daily-log-entries"
TUTOR_EXCEPTION_BASE = "/api/tutor/expected-day-exceptions"
DIRECTOR_DAILY_LOG_BASE = "/api/director/daily-log-entries"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _school_year():
    return SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )


def _course(code: str):
    return Course.objects.create(name=f"Curso {code}", code=code)


def _director(course: Course, school_year: SchoolYear, *, suffix: str):
    from tests.helpers.director_scope import assign_director_to_course

    user = User.objects.create_user(
        username=f"dir_{suffix}",
        email=f"director.{suffix}@escola.example",
        role="director",
        password="pass",
    )
    assign_director_to_course(
        user,
        course,
        school_year=school_year,
        curricular_year=2,
        class_group_code="A",
        group_name=f"G {suffix}",
    )
    return user


def _company(course: Course, *, suffix: str, uses_tutors: bool = True):
    user = User.objects.create_user(
        username=f"co_{suffix}",
        email=f"{suffix}@company.test",
        role="company",
        password="pass",
    )
    return CompanyProfile.objects.create(
        user=user,
        nif=f"4{abs(hash(suffix)) % 10**8:08d}"[:9],
        legal_name=f"Empresa {suffix}",
        company_email=f"{suffix}@company.test",
        contact_name="C",
        contact_email="c@c.test",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
        uses_tutors=uses_tutors,
    )


def _tutor(company: CompanyProfile, *, suffix: str):
    user = User.objects.create_user(
        username=f"tu_{suffix}",
        email=f"tutor.{suffix}@company.test",
        role="company_tutor",
        password="pass",
    )
    CompanyTutor.objects.create(user=user, company=company)
    return user


def _assignment_with_tutor(*, course, company, year, director, suffix, tutor=None):
    internship = Internship.objects.create(
        company=company,
        course=course,
        title=f"Estágio {suffix}",
        description="D",
        slots=1,
        location="L",
        status=Internship.STATUS_ACTIVE,
        start_date=timezone.now().date() - timedelta(days=10),
        end_date=timezone.now().date() + timedelta(days=30),
    )
    student = User.objects.create_user(
        username=f"stud_{suffix}",
        email=f"a{suffix}@escola.example",
        role="student",
        password="pass",
    )
    profile = StudentProfile.objects.create(user=student, course=course)
    from tests.helpers.director_scope import ensure_class_group
    cg = ensure_class_group(course, school_year=year, curricular_year=2, code="A")
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=year,
        course=course,
        class_group="A",
        class_group_ref=cg,
        curricular_year=2,
    )
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
        company_tutor=tutor,
    )
    InternshipDailyLog.ensure_for_assignment(assignment)
    return assignment, student


def _submitted_daily_log_entry(assignment, *, days_ago: int = 1):
    return InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=timezone.localdate() - timedelta(days=days_ago),
        hours=6,
        activities_summary="Tarefa",
        status=InternshipDailyLogEntry.STATUS_SUBMITTED,
        submitted_at=timezone.now(),
    )


def _expected_day(assignment, *, days_ago: int, source_type=InternshipExpectedLogDay.SOURCE_PLANNED):
    return InternshipExpectedLogDay.objects.create(
        assignment=assignment,
        daily_log=assignment.daily_log,
        expected_date=timezone.localdate() - timedelta(days=days_ago),
        expected_hours=Decimal("6.0"),
        source_weekday="mon",
        source_type=source_type,
        status=InternshipExpectedLogDay.STATUS_PENDING,
    )


def _pending_exception(assignment, *, student):
    expected_day, _ = InternshipExpectedLogDay.objects.get_or_create(
        assignment=assignment,
        expected_date=timezone.localdate() - timedelta(days=2),
        defaults={
            "expected_hours": Decimal("6.0"),
            "source_weekday": "mon",
            "status": InternshipExpectedLogDay.STATUS_PENDING,
        },
    )
    return InternshipExpectedDayException.objects.create(
        expected_day=expected_day,
        exception_type=InternshipExpectedDayException.TYPE_ABSENCE,
        reason_code=InternshipExpectedDayException.REASON_MEDICAL,
        student_note="Atestado",
        status=InternshipExpectedDayException.STATUS_PENDING,
        submitted_by=student,
    )


# ---------------------------------------------------------------------------
# Daily log review — tutor path
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_tutor_cannot_approve_daily_log_entry_on_owned_assignment():
    """A validação pedagógica do sumário é exclusiva do Diretor de Curso.

    O tutor apenas sinaliza divergência (``needs_changes``); aprovar o dia
    devolve 403.
    """
    year = _school_year()
    course = _course("DLT1")
    director = _director(course, year, suffix="dlt1")
    company = _company(course, suffix="dlt1")
    tutor = _tutor(company, suffix="dlt1")
    assignment, _ = _assignment_with_tutor(
        course=course, company=company, year=year, director=director, suffix="dlt1", tutor=tutor
    )
    entry = _submitted_daily_log_entry(assignment)

    client = APIClient()
    client.force_authenticate(user=tutor)
    response = client.post(
        f"{TUTOR_DAILY_LOG_BASE}/{entry.id}/review/",
        {"decision": "approved"},
        format="json",
    )
    assert response.status_code == status.HTTP_403_FORBIDDEN, response.content
    entry.refresh_from_db()
    assert entry.status == InternshipDailyLogEntry.STATUS_SUBMITTED
    assert entry.reviewed_by_id is None


@pytest.mark.django_db
def test_tutor_assignment_history_returns_complete_owned_assignment_timeline():
    year = _school_year()
    course = _course("DLTH")
    director = _director(course, year, suffix="dlth")
    company = _company(course, suffix="dlth")
    tutor = _tutor(company, suffix="dlth")
    assignment, student = _assignment_with_tutor(
        course=course, company=company, year=year, director=director, suffix="dlth", tutor=tutor
    )

    approved_day = _expected_day(assignment, days_ago=9)
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        expected_day=approved_day,
        entry_date=approved_day.expected_date,
        hours=6,
        activities_summary="Aprovado",
        status=InternshipDailyLogEntry.STATUS_APPROVED,
    )
    pending_day = _expected_day(assignment, days_ago=8)
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        expected_day=pending_day,
        entry_date=pending_day.expected_date,
        hours=6,
        activities_summary="Pendente",
        status=InternshipDailyLogEntry.STATUS_SUBMITTED,
    )
    _expected_day(assignment, days_ago=7)

    excused_day = _expected_day(assignment, days_ago=6)
    InternshipExpectedDayException.objects.create(
        expected_day=excused_day,
        exception_type=InternshipExpectedDayException.TYPE_ABSENCE,
        reason_code=InternshipExpectedDayException.REASON_MEDICAL,
        student_note="Consulta",
        status=InternshipExpectedDayException.STATUS_APPROVED,
        submitted_by=student,
    )
    not_required_day = _expected_day(assignment, days_ago=5)
    InternshipExpectedDayException.objects.create(
        expected_day=not_required_day,
        exception_type=InternshipExpectedDayException.TYPE_NON_REQUIRED,
        reason_code=InternshipExpectedDayException.REASON_COMPANY,
        student_note="Dispensa",
        status=InternshipExpectedDayException.STATUS_APPROVED,
        submitted_by=student,
    )
    compensated_day = _expected_day(assignment, days_ago=4)
    compensation_day = _expected_day(
        assignment,
        days_ago=3,
        source_type=InternshipExpectedLogDay.SOURCE_COMPENSATION,
    )
    InternshipExpectedDayException.objects.create(
        expected_day=compensated_day,
        exception_type=InternshipExpectedDayException.TYPE_ABSENCE,
        reason_code=InternshipExpectedDayException.REASON_PERSONAL,
        student_note="Compensar",
        requires_compensation=True,
        compensation_date=compensation_day.expected_date,
        compensation_expected_day=compensation_day,
        status=InternshipExpectedDayException.STATUS_APPROVED,
        submitted_by=student,
    )
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        expected_day=compensation_day,
        entry_date=compensation_day.expected_date,
        hours=6,
        activities_summary="Compensação",
        status=InternshipDailyLogEntry.STATUS_SUBMITTED,
    )
    extraordinary = InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=timezone.localdate() - timedelta(days=2),
        hours=2,
        source_type=InternshipDailyLogEntry.SOURCE_EXTRAORDINARY,
        extraordinary_reason="Atividade extra",
        activities_summary="Extraordinário",
        status=InternshipDailyLogEntry.STATUS_SUBMITTED,
    )

    client = APIClient()
    client.force_authenticate(user=tutor)
    response = client.get(f"/api/tutor/assignments/{assignment.id}/history/")

    assert response.status_code == status.HTTP_200_OK, response.content
    rows = response.data["results"]
    statuses = {row["status"] for row in rows}
    types = {row["type"] for row in rows}
    summaries = {row["summary"] for row in rows}
    assert {"approved", "submitted", "missing", "excused", "not_required"}.issubset(statuses)
    assert InternshipExpectedLogDay.SOURCE_COMPENSATION in types
    assert InternshipDailyLogEntry.SOURCE_EXTRAORDINARY in types
    assert "Aprovado" in summaries
    assert "Pendente" in summaries
    assert "Compensação" in summaries
    assert "Extraordinário" in summaries
    extra_row = next(row for row in rows if row["entry"] and row["entry"]["id"] == extraordinary.id)
    assert extra_row["expected_day_id"] is None


@pytest.mark.django_db
def test_tutor_assignment_history_rejects_assignment_from_other_tutor():
    year = _school_year()
    course = _course("DLTHX")
    director = _director(course, year, suffix="dlthx")
    company = _company(course, suffix="dlthx")
    tutor_a = _tutor(company, suffix="dlthxA")
    tutor_b = _tutor(company, suffix="dlthxB")
    assignment, _ = _assignment_with_tutor(
        course=course, company=company, year=year, director=director, suffix="dlthx", tutor=tutor_a
    )

    client = APIClient()
    client.force_authenticate(user=tutor_b)
    response = client.get(f"/api/tutor/assignments/{assignment.id}/history/")

    assert response.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_tutor_rejects_daily_log_entry_with_feedback():
    year = _school_year()
    course = _course("DLT2")
    director = _director(course, year, suffix="dlt2")
    company = _company(course, suffix="dlt2")
    tutor = _tutor(company, suffix="dlt2")
    assignment, student = _assignment_with_tutor(
        course=course, company=company, year=year, director=director, suffix="dlt2", tutor=tutor
    )
    entry = _submitted_daily_log_entry(assignment)

    client = APIClient()
    client.force_authenticate(user=tutor)
    response = client.post(
        f"{TUTOR_DAILY_LOG_BASE}/{entry.id}/review/",
        {"decision": "needs_changes", "director_feedback": "Falta detalhe na atividade."},
        format="json",
    )
    assert response.status_code == status.HTTP_200_OK
    entry.refresh_from_db()
    assert entry.status == InternshipDailyLogEntry.STATUS_NEEDS_CHANGES
    assert entry.director_feedback == "Falta detalhe na atividade."
    # Student receives DAILY_LOG_REJECTED (unchanged from Phase pre-4).
    assert Notification.objects.filter(
        recipient=student, type=NotificationType.DAILY_LOG_REJECTED
    ).exists()
    # The divergence signal escalates to the Course Director for pedagogical review.
    assert Notification.objects.filter(
        recipient=director, type=NotificationType.PENDING_DAILY_LOG_REVIEW
    ).exists()


@pytest.mark.django_db
def test_tutor_confirms_attendance_present_on_owned_assignment():
    year = _school_year()
    course = _course("DLATT")
    director = _director(course, year, suffix="dlatt")
    company = _company(course, suffix="dlatt")
    tutor = _tutor(company, suffix="dlatt")
    assignment, _ = _assignment_with_tutor(
        course=course, company=company, year=year, director=director, suffix="dlatt", tutor=tutor
    )
    entry = _submitted_daily_log_entry(assignment)

    client = APIClient()
    client.force_authenticate(user=tutor)
    response = client.post(
        f"{TUTOR_DAILY_LOG_BASE}/{entry.id}/confirm-attendance/",
        {"attendance": "present"},
        format="json",
    )
    assert response.status_code == status.HTTP_200_OK, response.content
    entry.refresh_from_db()
    assert entry.attendance_status == InternshipDailyLogEntry.ATTENDANCE_PRESENT
    assert entry.attendance_confirmed_by_id == tutor.id
    # Pedagogical status is untouched by the attendance confirmation.
    assert entry.status == InternshipDailyLogEntry.STATUS_SUBMITTED


@pytest.mark.django_db
def test_tutor_cannot_review_entry_of_other_tutor():
    year = _school_year()
    course = _course("DLTX")
    director = _director(course, year, suffix="dltx")
    company = _company(course, suffix="dltx")
    tutor_a = _tutor(company, suffix="dltxA")
    tutor_b = _tutor(company, suffix="dltxB")
    assignment, _ = _assignment_with_tutor(
        course=course, company=company, year=year, director=director, suffix="dltx", tutor=tutor_b
    )
    entry = _submitted_daily_log_entry(assignment)

    client = APIClient()
    client.force_authenticate(user=tutor_a)
    response = client.post(
        f"{TUTOR_DAILY_LOG_BASE}/{entry.id}/review/",
        {"decision": "approved"},
        format="json",
    )
    assert response.status_code == status.HTTP_404_NOT_FOUND
    entry.refresh_from_db()
    assert entry.status == InternshipDailyLogEntry.STATUS_SUBMITTED


@pytest.mark.django_db
def test_tutor_review_blocked_when_company_does_not_use_tutors():
    year = _school_year()
    course = _course("DLO")
    director = _director(course, year, suffix="dlo")
    company = _company(course, suffix="dlo", uses_tutors=False)
    tutor = _tutor(company, suffix="dlo")
    assignment, _ = _assignment_with_tutor(
        course=course, company=company, year=year, director=director, suffix="dlo", tutor=tutor
    )
    entry = _submitted_daily_log_entry(assignment)

    client = APIClient()
    client.force_authenticate(user=tutor)
    response = client.post(
        f"{TUTOR_DAILY_LOG_BASE}/{entry.id}/review/",
        {"decision": "approved"},
        format="json",
    )
    assert response.status_code == status.HTTP_403_FORBIDDEN
    entry.refresh_from_db()
    assert entry.status == InternshipDailyLogEntry.STATUS_SUBMITTED


@pytest.mark.django_db
def test_director_can_validate_daily_log_even_when_tutor_present():
    """The Course Director is the final pedagogical authority.

    Even when an operational tutor exists, only the Director closes the day
    pedagogically (the tutor/company merely signal divergences).
    """
    year = _school_year()
    course = _course("DLDIR")
    director = _director(course, year, suffix="dldir")
    company = _company(course, suffix="dldir")
    tutor = _tutor(company, suffix="dldir")
    assignment, _ = _assignment_with_tutor(
        course=course, company=company, year=year, director=director, suffix="dldir", tutor=tutor
    )
    entry = _submitted_daily_log_entry(assignment)

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.post(
        f"{DIRECTOR_DAILY_LOG_BASE}/{entry.id}/review/",
        {"decision": "approved", "director_feedback": "Validado pelo DC."},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )
    assert response.status_code == status.HTTP_200_OK, response.content
    entry.refresh_from_db()
    assert entry.status == InternshipDailyLogEntry.STATUS_APPROVED
    assert entry.reviewed_by_id == director.id


@pytest.mark.django_db
def test_company_cannot_review_daily_log_when_tutor_present():
    year = _school_year()
    course = _course("DLCOMPANYBLOCK")
    director = _director(course, year, suffix="dlcompanyblock")
    company = _company(course, suffix="dlcompanyblock")
    tutor = _tutor(company, suffix="dlcompanyblock")
    assignment, _ = _assignment_with_tutor(
        course=course,
        company=company,
        year=year,
        director=director,
        suffix="dlcompanyblock",
        tutor=tutor,
    )
    entry = _submitted_daily_log_entry(assignment)

    client = APIClient()
    client.force_authenticate(user=company.user)
    response = client.post(
        f"/api/company/internships/{assignment.id}/daily-log-entries/{entry.id}/review/",
        {"decision": "approved"},
        format="json",
    )
    assert response.status_code == status.HTTP_403_FORBIDDEN, response.content
    entry.refresh_from_db()
    assert entry.status == InternshipDailyLogEntry.STATUS_SUBMITTED
    assert entry.reviewed_by_id is None


# ---------------------------------------------------------------------------
# Exception review — tutor path
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_tutor_approves_exception_on_owned_assignment():
    year = _school_year()
    course = _course("EXT1")
    director = _director(course, year, suffix="ext1")
    company = _company(course, suffix="ext1")
    tutor = _tutor(company, suffix="ext1")
    assignment, student = _assignment_with_tutor(
        course=course, company=company, year=year, director=director, suffix="ext1", tutor=tutor
    )
    exception = _pending_exception(assignment, student=student)

    client = APIClient()
    client.force_authenticate(user=tutor)
    response = client.post(
        f"/api/tutor/expected-day-exceptions/{exception.id}/review/",
        {"decision": "approved", "director_decision_note": "OK"},
        format="json",
    )
    assert response.status_code == status.HTTP_200_OK, response.content
    exception.refresh_from_db()
    assert exception.status == InternshipExpectedDayException.STATUS_APPROVED
    assert exception.reviewed_by_id == tutor.id


@pytest.mark.django_db
def test_tutor_cannot_review_exception_of_other_tutor():
    year = _school_year()
    course = _course("EXTX")
    director = _director(course, year, suffix="extx")
    company = _company(course, suffix="extx")
    tutor_a = _tutor(company, suffix="extxA")
    tutor_b = _tutor(company, suffix="extxB")
    assignment, student = _assignment_with_tutor(
        course=course, company=company, year=year, director=director, suffix="extx", tutor=tutor_b
    )
    exception = _pending_exception(assignment, student=student)

    client = APIClient()
    client.force_authenticate(user=tutor_a)
    response = client.post(
        f"/api/tutor/expected-day-exceptions/{exception.id}/review/",
        {"decision": "approved"},
        format="json",
    )
    assert response.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_tutor_lists_only_pending_exceptions_of_own_assignments():
    year = _school_year()
    course = _course("EXL")
    director = _director(course, year, suffix="exl")
    company = _company(course, suffix="exl")
    tutor_a = _tutor(company, suffix="exlA")
    tutor_b = _tutor(company, suffix="exlB")
    assignment_a, student_a = _assignment_with_tutor(
        course=course, company=company, year=year, director=director, suffix="exlA", tutor=tutor_a
    )
    assignment_b, student_b = _assignment_with_tutor(
        course=course, company=company, year=year, director=director, suffix="exlB", tutor=tutor_b
    )
    own = _pending_exception(assignment_a, student=student_a)
    _pending_exception(assignment_b, student=student_b)

    client = APIClient()
    client.force_authenticate(user=tutor_a)
    response = client.get(f"{TUTOR_EXCEPTION_BASE}/")
    assert response.status_code == status.HTTP_200_OK
    payload = response.json()
    results = payload["results"] if isinstance(payload, dict) and "results" in payload else payload
    ids = {item["id"] for item in results}
    assert str(own.id) in ids
    assert len(ids) == 1


# ---------------------------------------------------------------------------
# Notification rerouting
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_sync_notifications_routes_to_tutor_and_company_when_tutor_present():
    year = _school_year()
    course = _course("NOT1")
    director = _director(course, year, suffix="not1")
    company = _company(course, suffix="not1")
    tutor = _tutor(company, suffix="not1")
    assignment, _ = _assignment_with_tutor(
        course=course, company=company, year=year, director=director, suffix="not1", tutor=tutor
    )
    _submitted_daily_log_entry(assignment)

    sync_assignment_notifications(assignment)

    tutor_review = Notification.objects.filter(
        recipient=tutor, type=NotificationType.PENDING_DAILY_LOG_REVIEW
    )
    company_review = Notification.objects.filter(
        recipient=company.user, type=NotificationType.PENDING_DAILY_LOG_REVIEW
    )
    director_review = Notification.objects.filter(
        recipient=director, type=NotificationType.PENDING_DAILY_LOG_REVIEW
    )
    assert tutor_review.exists()
    assert tutor_review.first().link.startswith("/tutor/assignments/")
    assert company_review.exists()
    assert company_review.first().link.startswith("/company/assignments/")
    assert director_review.exists()
    assert director_review.first().link.startswith("/director/")


@pytest.mark.django_db
def test_sync_notifications_does_not_route_to_company_fyi_without_uses_tutors():
    year = _school_year()
    course = _course("NOT2")
    director = _director(course, year, suffix="not2")
    company = _company(course, suffix="not2", uses_tutors=False)
    tutor = _tutor(company, suffix="not2")
    assignment, _ = _assignment_with_tutor(
        course=course, company=company, year=year, director=director, suffix="not2", tutor=tutor
    )
    _submitted_daily_log_entry(assignment)

    sync_assignment_notifications(assignment)

    assert not Notification.objects.filter(
        recipient=tutor, type=NotificationType.PENDING_DAILY_LOG_REVIEW
    ).exists()
    assert Notification.objects.filter(
        recipient=company.user, type=NotificationType.PENDING_DAILY_LOG_REVIEW
    ).exists()
    # Director still receives the actionable notification.
    assert Notification.objects.filter(
        recipient=director, type=NotificationType.PENDING_DAILY_LOG_REVIEW
    ).exists()


@pytest.mark.django_db
def test_sync_notifications_keeps_director_only_without_tutor():
    year = _school_year()
    course = _course("NOT3")
    director = _director(course, year, suffix="not3")
    company = _company(course, suffix="not3")  # uses_tutors=True but no tutor attached
    assignment, _ = _assignment_with_tutor(
        course=course, company=company, year=year, director=director, suffix="not3", tutor=None
    )
    _submitted_daily_log_entry(assignment)

    sync_assignment_notifications(assignment)

    assert Notification.objects.filter(
        recipient=director, type=NotificationType.PENDING_DAILY_LOG_REVIEW
    ).exists()
    assert Notification.objects.filter(
        recipient=company.user, type=NotificationType.PENDING_DAILY_LOG_REVIEW
    ).exists()


# ---------------------------------------------------------------------------
# Read-only paths stay isolated and company stays out of operations
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_company_user_cannot_use_tutor_review_endpoint():
    year = _school_year()
    course = _course("CRO")
    director = _director(course, year, suffix="cro")
    company = _company(course, suffix="cro")
    tutor = _tutor(company, suffix="cro")
    assignment, _ = _assignment_with_tutor(
        course=course, company=company, year=year, director=director, suffix="cro", tutor=tutor
    )
    entry = _submitted_daily_log_entry(assignment)

    client = APIClient()
    client.force_authenticate(user=company.user)
    response = client.post(
        f"{TUTOR_DAILY_LOG_BASE}/{entry.id}/review/",
        {"decision": "approved"},
        format="json",
    )
    assert response.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_tutor_review_list_isolates_per_tutor():
    year = _school_year()
    course = _course("LST")
    director = _director(course, year, suffix="lst")
    company = _company(course, suffix="lst")
    tutor_a = _tutor(company, suffix="lstA")
    tutor_b = _tutor(company, suffix="lstB")
    assignment_a, _ = _assignment_with_tutor(
        course=course, company=company, year=year, director=director, suffix="lstA", tutor=tutor_a
    )
    assignment_b, _ = _assignment_with_tutor(
        course=course, company=company, year=year, director=director, suffix="lstB", tutor=tutor_b
    )
    entry_a = _submitted_daily_log_entry(assignment_a)
    _submitted_daily_log_entry(assignment_b)

    client = APIClient()
    client.force_authenticate(user=tutor_a)
    response = client.get(f"{TUTOR_DAILY_LOG_BASE}/")
    assert response.status_code == status.HTTP_200_OK
    payload = response.json()
    results = payload["results"] if isinstance(payload, dict) and "results" in payload else payload
    ids = {item["id"] for item in results}
    assert entry_a.id in ids
    assert len(ids) == 1
