from datetime import date
from decimal import Decimal

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import Internship, InternshipAssignment, InternshipDailyLogEntry, TimesheetEntry
from internships.services.expected_day_reconciliation import reconcile_expected_days_for_assignment
from internships.services.missing_day_reminders import process_missing_day_reminders_for_assignment
from internships.utils.schedule import replace_internship_schedule_days
from tests.helpers.director_scope import assign_director_to_course, ensure_class_group
from users.models import (
    CompanyCourseScope,
    CompanyProfile,
    CompanySchoolYearActivation,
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


def _mk_assignment(*, slug: str = "phase52", required_minutes: int = 720):
    school_year = SchoolYear.objects.create(
        code=f"2025/2026-{slug}",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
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
        nif=f"{880000000 + User.objects.count():09d}",
        legal_name=f"Empresa {slug}",
        company_email=company_user.email,
        contact_name="Contact",
        contact_email="contact@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
        uses_tutors=True,
    )
    CompanyCourseScope.objects.create(company=company, course=course, school_year=school_year, is_active=True)
    CompanySchoolYearActivation.objects.create(company=company, school_year=school_year, is_active=True)

    director = User.objects.create_user(
        username=f"director_{slug}",
        email=f"director_{slug}@escola.example",
        role="director",
        password="pass",
    )
    assign_director_to_course(
        director,
        course,
        school_year=school_year,
        curricular_year=2,
        class_group_code=f"2A-{slug}",
        group_name=f"Grupo {slug}",
    )

    student = User.objects.create_user(
        username=f"student_{slug}",
        email=f"student_{slug}@escola.example",
        role="student",
        password="pass",
        first_name="Ana",
        last_name="Aluno",
    )
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
    cg = ensure_class_group(course, school_year=school_year, curricular_year=2, code=f"2A-{slug}")
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=school_year,
        course=course,
        class_group=f"2A-{slug}",
        class_group_ref=cg,
        curricular_year=2,
        required_total_minutes=required_minutes,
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
        final_end_date=date(2025, 10, 7),
        final_weekdays=["mon", "tue"],
        final_time_start="09:00",
        final_time_end="17:00",
        final_break_minutes=60,
        final_total_minutes=420,
        required_total_minutes=required_minutes,
    )
    replace_internship_schedule_days(
        internship,
        "final",
        [
            {"weekday": "mon", "expected_hours": Decimal("7.0"), "is_active": True},
            {"weekday": "tue", "expected_hours": Decimal("5.0"), "is_active": True},
        ],
    )
    tutor_user = User.objects.create_user(
        username=f"tutor_{slug}",
        email=f"tutor_{slug}@example.com",
        role="company_tutor",
        password="pass",
    )
    CompanyTutor.objects.create(user=tutor_user, company=company)

    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
        company_tutor=tutor_user,
    )
    return school_year, director, student, tutor_user, assignment


@pytest.mark.django_db
def test_canonical_daily_log_flow_updates_progress_missing_days_and_reminders():
    school_year, director, student, tutor, assignment = _mk_assignment()
    assert assignment.daily_log is not None
    assert assignment.expected_log_days.count() == 2

    student_client = APIClient()
    student_client.force_authenticate(student)
    create_response = student_client.post(
        "/api/daily-log-entries/",
        {
            "entry_date": "2025-10-06",
            "hours": 7,
            "activities_summary": "Primeiro dia",
            "observations_by_student": "Tudo bem.",
            "status": "submitted",
        },
        format="json",
    )
    assert create_response.status_code == status.HTTP_201_CREATED
    entry_id = create_response.data["id"]

    # O tutor da empresa apenas sinaliza divergência/ausência; não fecha o dia.
    tutor_client = APIClient()
    tutor_client.force_authenticate(tutor)
    review_needs_changes = tutor_client.post(
        f"/api/tutor/daily-log-entries/{entry_id}/review/",
        {"decision": "needs_changes", "director_feedback": "Detalhar melhor."},
        format="json",
    )
    assert review_needs_changes.status_code == status.HTTP_200_OK

    patch_response = student_client.patch(
        f"/api/daily-log-entries/{entry_id}/",
        {
            "hours": 7,
            "activities_summary": "Primeiro dia revisto",
            "status": "submitted",
        },
        format="json",
    )
    assert patch_response.status_code == status.HTTP_200_OK

    # A validação pedagógica que fecha oficialmente o dia é exclusiva do DC.
    director_review_client = APIClient()
    director_review_client.force_authenticate(director)
    review_approved = director_review_client.post(
        f"/api/director/daily-log-entries/{entry_id}/review/",
        {"decision": "approved", "director_feedback": "Validado."},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )
    assert review_approved.status_code == status.HTTP_200_OK

    assignment.daily_log.refresh_from_db()
    first_expected_day = assignment.expected_log_days.get(expected_date=date(2025, 10, 6))
    first_expected_day.refresh_from_db()
    assert assignment.daily_log.submitted_hours == 7
    assert assignment.daily_log.approved_hours == 7
    assert first_expected_day.status == "approved"

    reconcile_expected_days_for_assignment(assignment, today=date(2025, 10, 8))
    reminder = process_missing_day_reminders_for_assignment(assignment, today=date(2025, 10, 8))
    second_expected_day = assignment.expected_log_days.get(expected_date=date(2025, 10, 7))
    second_expected_day.refresh_from_db()

    assert second_expected_day.status == "missing"
    assert reminder is not None
    assert reminder.missing_count == 1
    assert Notification.objects.filter(type="internship_daily_log_missing").count() == 1

    summary_response = student_client.get("/api/daily-logs/me/")
    assert summary_response.status_code == status.HTTP_200_OK
    assert summary_response.data["approved_hours"] == 7
    assert summary_response.data["missing_expected_days_count"] == 1

    director_client = APIClient()
    director_client.force_authenticate(director)
    assignment_list = director_client.get(
        "/api/assignments/",
        {"school_year": school_year.code, "student_id": student.id},
        HTTP_X_ACTING_CONTEXT="director",
    )
    assert assignment_list.status_code == status.HTTP_200_OK
    assert assignment_list.data["results"][0]["approved_minutes"] == 420


@pytest.mark.django_db
def test_assignment_list_prefers_canonical_daily_log_over_legacy_timesheet_overlap():
    school_year, director, student, _tutor, assignment = _mk_assignment(slug="overlap", required_minutes=720)
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=date(2025, 10, 6),
        hours=7,
        activities_summary="Dia",
        status=InternshipDailyLogEntry.STATUS_APPROVED,
    )
    TimesheetEntry.objects.create(
        internship=assignment.internship,
        student=student,
        academic_year=school_year.code,
        date=date(2025, 10, 6),
        start_time="09:00",
        end_time="17:00",
        break_minutes=0,
        total_minutes=600,
        status=TimesheetEntry.STATUS_APPROVED,
    )

    client = APIClient()
    client.force_authenticate(director)
    response = client.get(
        "/api/assignments/",
        {"school_year": school_year.code, "student_id": student.id},
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.data["results"][0]["approved_minutes"] == 420
