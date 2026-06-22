from datetime import date, timedelta

import pytest
from django.core.exceptions import ValidationError

from internships.models import Internship, InternshipAssignment, InternshipDailyLog, InternshipDailyLogEntry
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


def _mk_assignment(*, status=InternshipAssignment.STATUS_ACCEPTED, required_minutes=600):
    year = _mk_school_year()
    course = Course.objects.create(name="TIS", code=f"TIS-{User.objects.count()}")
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
        required_total_minutes=required_minutes,
    )
    company = _mk_company(email=f"company_{User.objects.count()}@company.com", nif=str(200000000 + User.objects.count()))
    internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=year,
        title="Estágio Teste",
        description="Descrição",
        slots=1,
        location="Cidade Exemplo",
        status=Internship.STATUS_ACTIVE if status == InternshipAssignment.STATUS_ACCEPTED else Internship.STATUS_APPROVED,
        start_date=year.starts_on + timedelta(days=15),
        end_date=year.starts_on + timedelta(days=45),
        required_total_minutes=required_minutes,
    )
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=status,
    )
    return assignment


@pytest.mark.django_db
def test_accepted_assignment_auto_creates_daily_log():
    assignment = _mk_assignment(status=InternshipAssignment.STATUS_ACCEPTED, required_minutes=600)

    daily_log = InternshipDailyLog.objects.get(assignment=assignment)

    assert daily_log.student == assignment.enrollment.student_profile.user
    assert daily_log.director == assignment.proposed_by
    assert daily_log.company == assignment.internship.company
    assert daily_log.school_year == assignment.enrollment.school_year
    assert daily_log.total_required_hours == 10
    assert daily_log.status == InternshipDailyLog.STATUS_ACTIVE


@pytest.mark.django_db
def test_daily_log_can_be_recreated_manually_for_accepted_assignment():
    assignment = _mk_assignment(status=InternshipAssignment.STATUS_ACCEPTED, required_minutes=720)
    assignment.daily_log.delete()

    daily_log = InternshipDailyLog.ensure_for_assignment(assignment)

    assert InternshipDailyLog.objects.filter(assignment=assignment).count() == 1
    assert daily_log.total_required_hours == 12


@pytest.mark.django_db
def test_daily_log_entry_valid_case():
    assignment = _mk_assignment()
    daily_log = assignment.daily_log
    entry_date = assignment.internship.start_date + timedelta(days=1)

    entry = InternshipDailyLogEntry.objects.create(
        daily_log=daily_log,
        assignment=assignment,
        entry_date=entry_date,
        hours=6,
        activities_summary="Apoio às tarefas diárias.",
        observations_by_student="Tudo conforme previsto.",
    )

    assert entry.status == InternshipDailyLogEntry.STATUS_DRAFT
    daily_log.refresh_from_db()
    assert daily_log.submitted_hours == 0
    assert daily_log.approved_hours == 0


@pytest.mark.django_db
def test_daily_log_entry_duplicate_date_fails():
    assignment = _mk_assignment()
    daily_log = assignment.daily_log
    entry_date = assignment.internship.start_date + timedelta(days=2)

    InternshipDailyLogEntry.objects.create(
        daily_log=daily_log,
        assignment=assignment,
        entry_date=entry_date,
        hours=5,
        activities_summary="Primeiro registo.",
    )

    with pytest.raises(ValidationError):
        InternshipDailyLogEntry.objects.create(
            daily_log=daily_log,
            assignment=assignment,
            entry_date=entry_date,
            hours=4,
            activities_summary="Registo duplicado.",
        )


@pytest.mark.django_db
def test_daily_log_entry_invalid_hours_fail():
    assignment = _mk_assignment()
    daily_log = assignment.daily_log
    entry_date = assignment.internship.start_date + timedelta(days=1)

    with pytest.raises(ValidationError):
        InternshipDailyLogEntry.objects.create(
            daily_log=daily_log,
            assignment=assignment,
            entry_date=entry_date,
            hours=0,
            activities_summary="Horas inválidas.",
        )

    with pytest.raises(ValidationError):
        InternshipDailyLogEntry.objects.create(
            daily_log=daily_log,
            assignment=assignment,
            entry_date=entry_date,
            hours=25,
            activities_summary="Demasiadas horas.",
        )


@pytest.mark.django_db
def test_only_accepted_assignment_can_create_entries():
    assignment = _mk_assignment(status=InternshipAssignment.STATUS_ACCEPTED)
    daily_log = assignment.daily_log
    assignment.status = InternshipAssignment.STATUS_PROPOSED
    assignment.save(update_fields=["status"])

    with pytest.raises(ValidationError):
        InternshipDailyLogEntry.objects.create(
            daily_log=daily_log,
            assignment=assignment,
            entry_date=assignment.internship.start_date,
            hours=6,
            activities_summary="Tentativa inválida.",
        )


@pytest.mark.django_db
def test_daily_log_entry_outside_internship_period_fails():
    assignment = _mk_assignment()
    daily_log = assignment.daily_log

    with pytest.raises(ValidationError):
        InternshipDailyLogEntry.objects.create(
            daily_log=daily_log,
            assignment=assignment,
            entry_date=assignment.internship.start_date - timedelta(days=1),
            hours=4,
            activities_summary="Fora do período.",
        )


@pytest.mark.django_db
def test_daily_log_recalculates_submitted_and_approved_hours():
    assignment = _mk_assignment(required_minutes=900)
    daily_log = assignment.daily_log
    first_day = assignment.internship.start_date

    InternshipDailyLogEntry.objects.create(
        daily_log=daily_log,
        assignment=assignment,
        entry_date=first_day,
        hours=5,
        activities_summary="Dia 1",
        status=InternshipDailyLogEntry.STATUS_SUBMITTED,
    )
    InternshipDailyLogEntry.objects.create(
        daily_log=daily_log,
        assignment=assignment,
        entry_date=first_day + timedelta(days=1),
        hours=4,
        activities_summary="Dia 2",
        status=InternshipDailyLogEntry.STATUS_APPROVED,
    )
    InternshipDailyLogEntry.objects.create(
        daily_log=daily_log,
        assignment=assignment,
        entry_date=first_day + timedelta(days=2),
        hours=3,
        activities_summary="Dia 3",
        status=InternshipDailyLogEntry.STATUS_NEEDS_CHANGES,
    )

    daily_log.refresh_from_db()
    assert daily_log.get_total_hours_submitted() == 12
    assert daily_log.get_total_hours_approved() == 4
    assert daily_log.get_remaining_hours() == 11
    assert daily_log.status == InternshipDailyLog.STATUS_ACTIVE


@pytest.mark.django_db
def test_daily_log_status_transitions_update_aggregates():
    assignment = _mk_assignment(required_minutes=480)
    daily_log = assignment.daily_log
    entry = InternshipDailyLogEntry.objects.create(
        daily_log=daily_log,
        assignment=assignment,
        entry_date=assignment.internship.start_date,
        hours=8,
        activities_summary="Jornada completa",
    )

    entry.status = InternshipDailyLogEntry.STATUS_SUBMITTED
    entry.save()
    daily_log.refresh_from_db()
    assert daily_log.submitted_hours == 8
    assert daily_log.approved_hours == 0
    assert entry.submitted_at is not None

    entry.status = InternshipDailyLogEntry.STATUS_APPROVED
    entry.reviewed_by = assignment.proposed_by
    entry.save()
    daily_log.refresh_from_db()
    entry.refresh_from_db()

    assert daily_log.submitted_hours == 8
    assert daily_log.approved_hours == 8
    assert daily_log.status == InternshipDailyLog.STATUS_COMPLETED
    assert entry.reviewed_at is not None
