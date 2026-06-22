from datetime import date, timedelta
from decimal import Decimal

import pytest

from internships.models import (
    DocumentTemplate,
    Internship,
    InternshipAssignment,
    InternshipDailyLogEntry,
    InternshipExpectedDayException,
)
from internships.services.assignment_notifications import sync_assignment_notifications
from internships.services.expected_days import generate_expected_days_for_assignment
from internships.utils.schedule import replace_internship_schedule_days
from tests.helpers.director_scope import assign_director_to_course, ensure_class_group
from users.models import (
    CompanyProfile,
    Course,
    DirectorCourse,
    DirectorProfile,
    Notification,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    User,
)
from users.services.notification_targets import (
    director_pending_daily_logs_url,
    director_pending_exceptions_url,
)


def _assignment(slug="notif", *, assign_director_scope=True):
    school_year = SchoolYear.objects.create(
        code="2030/2031",
        starts_on=date(2030, 9, 1),
        ends_on=date(2031, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name=f"Curso {slug}", code=f"N{slug[:4].upper()}")
    director = User.objects.create_user(
        username=f"dir_{slug}",
        email=f"dir_{slug}@escola.example",
        role="director",
        password="pass",
    )
    DirectorProfile.objects.get_or_create(user=director)
    student = User.objects.create_user(
        username=f"student_{slug}",
        email=f"student_{slug}@escola.example",
        role="student",
        password="pass",
    )
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
    class_group = ensure_class_group(course, school_year=school_year, curricular_year=2, code=f"A{slug[:8]}")
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=school_year,
        course=course,
        curricular_year=2,
        class_group=class_group.code,
        class_group_ref=class_group,
        required_total_minutes=600,
    )
    if assign_director_scope:
        assign_director_to_course(
            director,
            course,
            school_year=school_year,
            curricular_year=2,
            class_group=class_group,
            group_name=f"Grupo notif {slug}",
        )
    company_user = User.objects.create_user(
        username=f"company_{slug}",
        email=f"company_{slug}@example.com",
        role="company",
        password="pass",
    )
    company = CompanyProfile.objects.create(
        user=company_user,
        nif=f"{910000000 + User.objects.count():09d}",
        legal_name=f"Empresa {slug}",
        company_email=company_user.email,
        contact_name="Contact",
        contact_email="contact@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        title=f"Estágio {slug}",
        description="Desc",
        location="Cidade Exemplo",
        slots=1,
        status=Internship.STATUS_ACTIVE,
        start_date=date(2026, 1, 5),
        end_date=date(2026, 1, 7),
        final_start_date=date(2026, 1, 5),
        final_end_date=date(2026, 1, 7),
        final_weekdays=["mon", "tue", "wed"],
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
            {"weekday": "mon", "expected_hours": Decimal("6.0"), "is_active": True},
            {"weekday": "tue", "expected_hours": Decimal("6.0"), "is_active": True},
            {"weekday": "wed", "expected_hours": Decimal("6.0"), "is_active": True},
        ],
    )
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    generate_expected_days_for_assignment(assignment, refresh=True)
    return assignment, student, director


@pytest.mark.django_db
def test_sync_assignment_notifications_creates_student_missing_daily_logs_notification_without_duplicates():
    assignment, student, _director = _assignment("miss")

    sync_assignment_notifications(assignment)
    sync_assignment_notifications(assignment)

    notes = Notification.objects.filter(
        recipient=student,
        type=Notification.TYPE_MISSING_DAILY_LOGS,
        is_read=False,
    )
    assert notes.count() == 1
    note = notes.get()
    assert note.link == "/student/daily-log"
    assert note.metadata["assignment_id"] == str(assignment.id)
    assert "sumário" in note.message


@pytest.mark.django_db
def test_sync_assignment_notifications_marks_legacy_missing_daily_log_reminder_read_when_resolved():
    assignment, student, _director = _assignment("legacy_miss")
    Notification.objects.create(
        recipient=student,
        type="internship_daily_log_missing",
        title="Sumários diários em falta",
        message="Tem sumários em falta.",
        link="/student/daily-log",
    )
    for expected_day in assignment.expected_log_days.all():
        InternshipDailyLogEntry.objects.create(
            daily_log=assignment.daily_log,
            assignment=assignment,
            entry_date=expected_day.expected_date,
            hours=1,
            activities_summary="Dia completo",
            status=InternshipDailyLogEntry.STATUS_APPROVED,
        )

    sync_assignment_notifications(assignment)

    note = Notification.objects.get(recipient=student, type="internship_daily_log_missing")
    assert note.is_read is True
    assert note.read_at is not None


@pytest.mark.django_db
def test_sync_assignment_notifications_creates_director_pending_daily_log_review_notification():
    assignment, _student, director = _assignment("review")
    expected_day = assignment.expected_log_days.order_by("expected_date").first()
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=expected_day.expected_date,
        hours=6,
        activities_summary="Trabalho submetido.",
        status=InternshipDailyLogEntry.STATUS_SUBMITTED,
    )

    sync_assignment_notifications(assignment)

    note = Notification.objects.get(
        recipient=director,
        type=Notification.TYPE_PENDING_DAILY_LOG_REVIEW,
        is_read=False,
    )
    assert note.title == "Sumários pendentes de revisão"
    assert note.link == director_pending_daily_logs_url(assignment)
    assert note.metadata["assignment_id"] == str(assignment.id)


@pytest.mark.django_db
def test_sync_marks_legacy_director_daily_log_link_read_before_creating_correct_target():
    assignment, _student, director = _assignment("legacy_review_link")
    expected_day = assignment.expected_log_days.order_by("expected_date").first()
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=expected_day.expected_date,
        hours=6,
        activities_summary="Trabalho submetido.",
        status=InternshipDailyLogEntry.STATUS_SUBMITTED,
    )
    legacy = Notification.objects.create(
        recipient=director,
        type=Notification.TYPE_PENDING_DAILY_LOG_REVIEW,
        title="Sumários submetidos (supervisão)",
        message="Existe um sumário submetido.",
        link=f"/director/assignments/{assignment.id}",
        metadata={
            "assignment_id": str(assignment.id),
            "notification_delivery": "supervision",
        },
    )

    sync_assignment_notifications(assignment)

    legacy.refresh_from_db()
    assert legacy.is_read is True
    current = Notification.objects.get(
        recipient=director,
        type=Notification.TYPE_PENDING_DAILY_LOG_REVIEW,
        is_read=False,
    )
    assert current.link == director_pending_daily_logs_url(assignment)


@pytest.mark.django_db
def test_sync_assignment_notifications_ignores_legacy_director_course_without_operational_scope():
    assignment, _student, director = _assignment("legacy_scope", assign_director_scope=False)
    DirectorCourse.objects.create(
        director=director.director_profile,
        course=assignment.enrollment.course,
        school_year=assignment.enrollment.school_year,
        is_active=True,
    )
    expected_day = assignment.expected_log_days.order_by("expected_date").first()
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=expected_day.expected_date,
        hours=6,
        activities_summary="Trabalho submetido.",
        status=InternshipDailyLogEntry.STATUS_SUBMITTED,
    )
    InternshipExpectedDayException.objects.create(
        expected_day=expected_day,
        exception_type=InternshipExpectedDayException.TYPE_ABSENCE,
        reason_code=InternshipExpectedDayException.REASON_MEDICAL,
        status=InternshipExpectedDayException.STATUS_PENDING,
        submitted_by=assignment.enrollment.student_profile.user,
    )
    DocumentTemplate.objects.create(
        code="LEGACY_SCOPE_DOC",
        name="Contrato de estágio",
        course=assignment.enrollment.course,
        school_year=assignment.enrollment.school_year,
        is_active=True,
        is_required=True,
    )

    sync_assignment_notifications(assignment)

    assert not Notification.objects.filter(
        recipient=director,
        type__in=[
            Notification.TYPE_PENDING_DAILY_LOG_REVIEW,
            Notification.TYPE_PENDING_EXCEPTION,
            Notification.TYPE_REQUIRED_DOCUMENT_MISSING,
            Notification.TYPE_READY_TO_COMPLETE,
        ],
        is_read=False,
    ).exists()


def _approve_all_expected_days(assignment):
    # Distribui as horas exigidas (``total_required_hours``) pelos dias esperados,
    # de modo a satisfazer o item "execução mínima" do checklist de conclusão
    # (horas aprovadas >= horas exigidas) sem exceder o teto de horas registáveis
    # por dia. Assim a atribuição fica genuinamente concluível.
    expected_days = list(assignment.expected_log_days.order_by("expected_date"))
    remaining = int(assignment.daily_log.total_required_hours or 0)
    for index, expected_day in enumerate(expected_days):
        days_left = len(expected_days) - index
        if remaining > 0:
            hours = min(remaining, -(-remaining // days_left))  # ceil(remaining / days_left)
        else:
            hours = max(1, int(expected_day.expected_hours))
        InternshipDailyLogEntry.objects.create(
            daily_log=assignment.daily_log,
            assignment=assignment,
            entry_date=expected_day.expected_date,
            hours=hours,
            activities_summary="Aprovado.",
            status=InternshipDailyLogEntry.STATUS_APPROVED,
        )
        remaining -= hours


@pytest.mark.django_db
def test_sync_marks_stale_missing_log_notification_as_read_when_resolved():
    assignment, student, _director = _assignment("stale")

    sync_assignment_notifications(assignment)

    assert Notification.objects.filter(
        recipient=student, type=Notification.TYPE_MISSING_DAILY_LOGS, is_read=False
    ).exists()

    _approve_all_expected_days(assignment)
    sync_assignment_notifications(assignment)

    assert not Notification.objects.filter(
        recipient=student, type=Notification.TYPE_MISSING_DAILY_LOGS, is_read=False
    ).exists()
    assert Notification.objects.filter(
        recipient=student, type=Notification.TYPE_MISSING_DAILY_LOGS, is_read=True
    ).exists()


@pytest.mark.django_db
def test_sync_creates_pending_exception_notifications_for_student_and_director():
    assignment, student, director = _assignment("exc")
    expected_day = assignment.expected_log_days.order_by("expected_date").first()
    InternshipExpectedDayException.objects.create(
        expected_day=expected_day,
        exception_type=InternshipExpectedDayException.TYPE_ABSENCE,
        reason_code=InternshipExpectedDayException.REASON_MEDICAL,
        status=InternshipExpectedDayException.STATUS_PENDING,
        submitted_by=student,
    )

    sync_assignment_notifications(assignment)

    student_note = Notification.objects.get(
        recipient=student, type=Notification.TYPE_PENDING_EXCEPTION, is_read=False
    )
    assert student_note.link == "/student/daily-log"

    director_note = Notification.objects.get(
        recipient=director, type=Notification.TYPE_PENDING_EXCEPTION, is_read=False
    )
    assert director_note.link == director_pending_exceptions_url(assignment)


@pytest.mark.django_db
def test_sync_creates_required_document_missing_notifications_for_student_and_director():
    assignment, student, director = _assignment("docs")
    DocumentTemplate.objects.create(
        code="T1",
        name="Contrato de estágio",
        course=assignment.enrollment.course,
        school_year=assignment.enrollment.school_year,
        is_active=True,
        is_required=True,
    )

    sync_assignment_notifications(assignment)

    student_note = Notification.objects.get(
        recipient=student, type=Notification.TYPE_REQUIRED_DOCUMENT_MISSING, is_read=False
    )
    assert student_note.link == "/student/daily-log"

    director_note = Notification.objects.get(
        recipient=director, type=Notification.TYPE_REQUIRED_DOCUMENT_MISSING, is_read=False
    )
    assert director_note.link == f"/director/assignments/{assignment.id}"


@pytest.mark.django_db
def test_sync_creates_ready_to_complete_notification_for_director():
    assignment, _student, director = _assignment("ready")
    _approve_all_expected_days(assignment)

    sync_assignment_notifications(assignment)

    note = Notification.objects.get(
        recipient=director, type=Notification.TYPE_READY_TO_COMPLETE, is_read=False
    )
    assert note.title == "Estágio pronto para conclusão"
    assert note.link == f"/director/assignments/{assignment.id}"


@pytest.mark.django_db
def test_sync_handles_assignment_without_proposed_by_director():
    assignment, student, _director = _assignment("nodir")
    assignment.proposed_by = None
    assignment.save(update_fields=["proposed_by"])

    sync_assignment_notifications(assignment)

    assert Notification.objects.filter(
        recipient=student, type=Notification.TYPE_MISSING_DAILY_LOGS, is_read=False
    ).exists()
    assert not Notification.objects.filter(
        recipient=_director, type__in=[
            Notification.TYPE_PENDING_DAILY_LOG_REVIEW,
            Notification.TYPE_PENDING_EXCEPTION,
            Notification.TYPE_REQUIRED_DOCUMENT_MISSING,
            Notification.TYPE_READY_TO_COMPLETE,
        ]
    ).exists()
