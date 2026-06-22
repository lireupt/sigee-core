from datetime import date
from decimal import Decimal
from io import StringIO

import pytest
from django.core.management import call_command

from internships.models import (
    Internship,
    InternshipAssignment,
    InternshipDailyLogEntry,
    InternshipExpectedLogDay,
    TimesheetEntry,
)
from internships.utils.schedule import replace_internship_schedule_days
from users.models import (
    CompanyCourseScope,
    CompanyProfile,
    CompanySchoolYearActivation,
    Course,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    User,
)


def _mk_assignment(*, slug: str):
    suffix = SchoolYear.objects.count() + 1
    school_year = SchoolYear.objects.create(
        code=f"25/26-A{suffix}",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_ACTIVE if suffix == 1 else SchoolYear.STATUS_PLANNED,
    )
    course = Course.objects.create(name=f"Curso {slug}", code=f"C-{slug.upper()}")

    company_user = User.objects.create_user(
        username=f"company_{slug}",
        email=f"company_{slug}@example.com",
        role="company",
        password="pass",
    )
    company = CompanyProfile.objects.create(
        user=company_user,
        nif=f"{870000000 + User.objects.count():09d}",
        legal_name=f"Empresa {slug}",
        company_email=company_user.email,
        contact_name="Contact",
        contact_email="contact@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    CompanyCourseScope.objects.create(company=company, course=course, school_year=school_year, is_active=True)
    CompanySchoolYearActivation.objects.create(company=company, school_year=school_year, is_active=True)

    director = User.objects.create_user(
        username=f"director_{slug}",
        email=f"director_{slug}@escola.example",
        role="director",
        password="pass",
    )
    group = OperationalGroup.objects.create(name=f"Grupo {slug}", is_active=True)
    OperationalGroupMembership.objects.create(group=group, user=director, role_in_group=OperationalGroupMembership.ROLE_DIRECTOR)
    OperationalGroupCourse.objects.create(group=group, course=course)

    student = User.objects.create_user(
        username=f"student_{slug}",
        email=f"student_{slug}@escola.example",
        role="student",
        password="pass",
    )
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=school_year,
        course=course,
        required_total_minutes=720,
    )

    internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        title=f"Estágio {slug}",
        description="Desc",
        location="Cidade Exemplo",
        slots=1,
        status=Internship.STATUS_APPROVED,
        final_start_date=date(2025, 10, 6),
        final_end_date=date(2025, 10, 10),
        final_weekdays=["mon"],
        final_time_start="09:00",
        final_time_end="17:00",
        final_break_minutes=60,
        final_total_minutes=420,
        required_total_minutes=720,
    )
    replace_internship_schedule_days(
        internship,
        "final",
        [{"weekday": "mon", "expected_hours": Decimal("7.0"), "is_active": True}],
    )
    return InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )


@pytest.mark.django_db
def test_audit_internship_integrity_reports_detectable_anomalies():
    assignment = _mk_assignment(slug="integrity")
    other_assignment = _mk_assignment(slug="integrity-other")

    assignment.daily_log.delete()
    entry = InternshipDailyLogEntry.objects.create(
        daily_log=other_assignment.daily_log,
        assignment=other_assignment,
        entry_date=date(2025, 10, 6),
        hours=7,
        activities_summary="Dia",
        status=InternshipDailyLogEntry.STATUS_SUBMITTED,
    )
    InternshipDailyLogEntry.objects.filter(pk=entry.pk).update(assignment=assignment)
    expected_day = other_assignment.expected_log_days.first()
    InternshipExpectedLogDay.objects.filter(pk=expected_day.pk).update(
        daily_log_id=None,
        status=InternshipExpectedLogDay.STATUS_APPROVED,
        entry_id=None,
    )

    out = StringIO()
    call_command("audit_internship_integrity", stdout=out)
    output = out.getvalue()

    assert "accepted_without_daily_log=1" in output
    assert "entries_with_assignment_mismatch=1" in output
    assert "expected_days_without_daily_log=1" in output
    assert "expected_days_with_status_but_no_entry=1" in output
    assert "summary anomalies_detected=4" in output


@pytest.mark.django_db
def test_audit_legacy_timesheets_reports_overlap_and_fallback_usage():
    overlap_assignment = _mk_assignment(slug="legacy-overlap")
    legacy_only_assignment = _mk_assignment(slug="legacy-only")

    InternshipDailyLogEntry.objects.create(
        daily_log=overlap_assignment.daily_log,
        assignment=overlap_assignment,
        entry_date=date(2025, 10, 6),
        hours=7,
        activities_summary="Dia",
        status=InternshipDailyLogEntry.STATUS_APPROVED,
    )
    overlap_student = overlap_assignment.enrollment.student_profile.user
    legacy_only_student = legacy_only_assignment.enrollment.student_profile.user

    TimesheetEntry.objects.create(
        internship=overlap_assignment.internship,
        student=overlap_student,
        academic_year=overlap_assignment.enrollment.school_year.code,
        date=date(2025, 10, 6),
        start_time="09:00",
        end_time="12:00",
        break_minutes=0,
        total_minutes=180,
        status=TimesheetEntry.STATUS_APPROVED,
    )
    TimesheetEntry.objects.create(
        internship=legacy_only_assignment.internship,
        student=legacy_only_student,
        academic_year=legacy_only_assignment.enrollment.school_year.code,
        date=date(2025, 10, 6),
        start_time="09:00",
        end_time="13:00",
        break_minutes=0,
        total_minutes=240,
        status=TimesheetEntry.STATUS_APPROVED,
    )

    out = StringIO()
    call_command("audit_legacy_timesheets", stdout=out)
    output = out.getvalue()

    assert "daily_log_source=daily_log" in output
    assert "daily_log_source=legacy_timesheet" in output
    assert "summary assignments_with_legacy=2 overlap_with_daily_log=1 canonical_wins=1 legacy_fallback_only=1" in output
