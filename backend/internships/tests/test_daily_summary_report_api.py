from datetime import date
from decimal import Decimal

import pytest
from django.core.files.storage import default_storage
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import (
    Internship,
    InternshipAssignment,
    InternshipDailyLogEntry,
    InternshipDailySummaryReport,
    TimesheetEntry,
)
from internships.utils.schedule import replace_internship_schedule_days
from tests.helpers.director_scope import assign_director_to_course, ensure_class_group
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


def _mk_assignment(*, slug: str = "summary", required_minutes: int = 420):
    school_year = SchoolYear.objects.create(
        code=f"25/26-{slug[:10]}",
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
        start_date=date(2025, 10, 6),
        end_date=date(2025, 10, 10),
        final_start_date=date(2025, 10, 6),
        final_end_date=date(2025, 10, 10),
        final_weekdays=["mon", "tue", "wed", "thu", "fri"],
        final_time_start="09:00",
        final_time_end="17:00",
        final_break_minutes=60,
        required_total_minutes=required_minutes,
    )
    replace_internship_schedule_days(
        internship,
        "final",
        [
            {"weekday": "mon", "expected_hours": Decimal("7.0"), "is_active": True},
            {"weekday": "tue", "expected_hours": Decimal("7.0"), "is_active": True},
            {"weekday": "wed", "expected_hours": Decimal("7.0"), "is_active": True},
            {"weekday": "thu", "expected_hours": Decimal("7.0"), "is_active": True},
            {"weekday": "fri", "expected_hours": Decimal("7.0"), "is_active": True},
        ],
    )
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    return school_year, director, student, company_user, assignment


@pytest.mark.django_db
def test_student_cannot_submit_daily_summary_report_when_approved_hours_are_insufficient(tmp_path, settings):
    settings.MEDIA_ROOT = tmp_path
    _school_year, _director, student, _company_user, assignment = _mk_assignment(slug="insufficient")
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=date(2025, 10, 6),
        hours=5,
        activities_summary="Dia insuficiente",
        status=InternshipDailyLogEntry.STATUS_APPROVED,
    )

    client = APIClient()
    client.force_authenticate(student)
    response = client.post("/api/daily-summary-report/me/submit/", format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "Faltam horas aprovadas" in response.data["error"]["fields"]["status"][0]


@pytest.mark.django_db
def test_student_cannot_submit_daily_summary_report_when_required_minutes_round_up(tmp_path, settings):
    settings.MEDIA_ROOT = tmp_path
    _school_year, _director, student, _company_user, assignment = _mk_assignment(
        slug="roundup",
        required_minutes=421,
    )
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=date(2025, 10, 6),
        hours=7,
        activities_summary="Ainda insuficiente por arredondamento",
        status=InternshipDailyLogEntry.STATUS_APPROVED,
    )

    client = APIClient()
    client.force_authenticate(student)
    response = client.post("/api/daily-summary-report/me/submit/", format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "(7/8 h)" in response.data["error"]["fields"]["status"][0]


@pytest.mark.django_db
def test_student_cannot_submit_daily_summary_report_when_entries_are_pending_review(tmp_path, settings):
    settings.MEDIA_ROOT = tmp_path
    _school_year, _director, student, _company_user, assignment = _mk_assignment(slug="pending", required_minutes=840)
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=date(2025, 10, 6),
        hours=7,
        activities_summary="Dia aprovado",
        status=InternshipDailyLogEntry.STATUS_APPROVED,
    )
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=date(2025, 10, 7),
        hours=7,
        activities_summary="Dia pendente",
        status=InternshipDailyLogEntry.STATUS_SUBMITTED,
    )

    client = APIClient()
    client.force_authenticate(student)
    response = client.post("/api/daily-summary-report/me/submit/", format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "pendentes de revisão" in response.data["error"]["fields"]["status"][0]


@pytest.mark.django_db
def test_student_can_preview_and_submit_daily_summary_report_when_ready(tmp_path, settings):
    settings.MEDIA_ROOT = tmp_path
    _school_year, _director, student, _company_user, assignment = _mk_assignment(slug="ready")
    approved_entry = InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=date(2025, 10, 6),
        hours=7,
        activities_summary="Dia aprovado",
        observations_by_student="Observações.",
        status=InternshipDailyLogEntry.STATUS_APPROVED,
    )
    TimesheetEntry.objects.create(
        internship=assignment.internship,
        student=student,
        academic_year=assignment.enrollment.school_year.code,
        date=date(2025, 10, 6),
        start_time="09:00",
        end_time="20:00",
        break_minutes=0,
        total_minutes=660,
        status=TimesheetEntry.STATUS_APPROVED,
    )

    client = APIClient()
    client.force_authenticate(student)

    assert InternshipDailySummaryReport.objects.filter(assignment=assignment).count() == 0

    daily_log_preview = client.get("/api/daily-logs/me/")
    assert daily_log_preview.status_code == status.HTTP_200_OK
    assert InternshipDailySummaryReport.objects.filter(assignment=assignment).count() == 0
    assert daily_log_preview.data["daily_summary_report"]["status"] == InternshipDailySummaryReport.STATUS_DRAFT
    assert daily_log_preview.data["daily_summary_report"]["id"] is None

    preview = client.get("/api/daily-summary-report/me/")
    assert preview.status_code == status.HTTP_200_OK
    assert preview.data["status"] == InternshipDailySummaryReport.STATUS_DRAFT
    assert preview.data["id"] is None
    assert preview.data["readiness"]["is_ready"] is True
    assert len(preview.data["snapshot"]["rows"]) == 1
    assert str(preview.data["snapshot"]["rows"][0]["entry_id"]) == str(approved_entry.id)
    assert InternshipDailySummaryReport.objects.filter(assignment=assignment).count() == 0

    submit = client.post("/api/daily-summary-report/me/submit/", format="json")
    assert submit.status_code == status.HTTP_200_OK
    assert submit.data["status"] == InternshipDailySummaryReport.STATUS_SUBMITTED
    assert submit.data["source_entry_count"] == 1
    assert submit.data["source_approved_hours"] == 7
    assert submit.data["generated_pdf_at"] is not None
    assert submit.data["pdf_url"].endswith(".pdf")

    report = InternshipDailySummaryReport.objects.get(assignment=assignment)
    assert report.generated_pdf.name.endswith(".pdf")
    assert default_storage.exists(report.generated_pdf.name)


@pytest.mark.django_db
def test_director_can_approve_daily_summary_report(tmp_path, settings):
    settings.MEDIA_ROOT = tmp_path
    school_year, director, student, _company_user, assignment = _mk_assignment(slug="approve")
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=date(2025, 10, 6),
        hours=7,
        activities_summary="Dia aprovado",
        status=InternshipDailyLogEntry.STATUS_APPROVED,
    )

    student_client = APIClient()
    student_client.force_authenticate(student)
    submit = student_client.post("/api/daily-summary-report/me/submit/", format="json")
    assert submit.status_code == status.HTTP_200_OK

    director_client = APIClient()
    director_client.force_authenticate(director)
    review = director_client.post(
        f"/api/director/daily-summary-reports/{submit.data['id']}/review/",
        {"decision": "approved"},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )
    assert review.status_code == status.HTTP_200_OK
    assert review.data["status"] == InternshipDailySummaryReport.STATUS_APPROVED
    assert review.data["reviewed_by"]["id"] == director.id
    assert review.data["assignment"]["school_year_code"] == school_year.code

    listing = director_client.get(
        "/api/director/daily-summary-reports/",
        HTTP_X_ACTING_CONTEXT="director",
    )
    assert listing.status_code == status.HTTP_200_OK
    assert listing.data["count"] == 1


@pytest.mark.django_db
def test_director_needs_changes_requires_feedback(tmp_path, settings):
    settings.MEDIA_ROOT = tmp_path
    _school_year, director, student, _company_user, assignment = _mk_assignment(slug="needs")
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=date(2025, 10, 6),
        hours=7,
        activities_summary="Dia aprovado",
        status=InternshipDailyLogEntry.STATUS_APPROVED,
    )

    student_client = APIClient()
    student_client.force_authenticate(student)
    submit = student_client.post("/api/daily-summary-report/me/submit/", format="json")
    assert submit.status_code == status.HTTP_200_OK

    director_client = APIClient()
    director_client.force_authenticate(director)
    invalid = director_client.post(
        f"/api/director/daily-summary-reports/{submit.data['id']}/review/",
        {"decision": "needs_changes"},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )
    assert invalid.status_code == status.HTTP_400_BAD_REQUEST
    assert "review_feedback" in invalid.data.get("error", {}).get("fields", {})

    valid = director_client.post(
        f"/api/director/daily-summary-reports/{submit.data['id']}/review/",
        {"decision": "needs_changes", "review_feedback": "Reveja as observações finais."},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )
    assert valid.status_code == status.HTTP_200_OK
    assert valid.data["status"] == InternshipDailySummaryReport.STATUS_NEEDS_CHANGES
    assert valid.data["review_feedback"] == "Reveja as observações finais."


@pytest.mark.django_db
def test_company_cannot_access_report_before_approval_but_can_after(tmp_path, settings):
    settings.MEDIA_ROOT = tmp_path
    _school_year, director, student, company_user, assignment = _mk_assignment(slug="company")
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=date(2025, 10, 6),
        hours=7,
        activities_summary="Dia aprovado",
        status=InternshipDailyLogEntry.STATUS_APPROVED,
    )

    student_client = APIClient()
    student_client.force_authenticate(student)
    submit = student_client.post("/api/daily-summary-report/me/submit/", format="json")
    assert submit.status_code == status.HTTP_200_OK

    company_client = APIClient()
    company_client.force_authenticate(company_user)
    before = company_client.get(f"/api/company/internships/{assignment.id}/")
    assert before.status_code == status.HTTP_200_OK
    assert before.data["daily_summary_report"] is None

    director_client = APIClient()
    director_client.force_authenticate(director)
    approve = director_client.post(
        f"/api/director/daily-summary-reports/{submit.data['id']}/review/",
        {"decision": "approved"},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )
    assert approve.status_code == status.HTTP_200_OK

    after = company_client.get(f"/api/company/internships/{assignment.id}/")
    assert after.status_code == status.HTTP_200_OK
    assert after.data["daily_summary_report"]["status"] == InternshipDailySummaryReport.STATUS_APPROVED
    assert after.data["daily_summary_report"]["pdf_url"].endswith(".pdf")


@pytest.mark.django_db
def test_out_of_scope_director_cannot_access_daily_summary_report(tmp_path, settings):
    settings.MEDIA_ROOT = tmp_path
    school_year, _director, student, _company_user, assignment = _mk_assignment(slug="scope")
    outsider = User.objects.create_user(
        username="outsider_summary",
        email="outsider_summary@escola.example",
        role="director",
        password="pass",
    )
    other_course = Course.objects.create(name="Outro Curso", code="OUT-SUM")
    group = OperationalGroup.objects.create(name="Grupo outsider summary", is_active=True)
    OperationalGroupMembership.objects.create(group=group, user=outsider, role_in_group=OperationalGroupMembership.ROLE_DIRECTOR)
    OperationalGroupCourse.objects.create(group=group, course=other_course)

    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=date(2025, 10, 6),
        hours=7,
        activities_summary="Dia aprovado",
        status=InternshipDailyLogEntry.STATUS_APPROVED,
    )
    student_client = APIClient()
    student_client.force_authenticate(student)
    submit = student_client.post("/api/daily-summary-report/me/submit/", format="json")
    assert submit.status_code == status.HTTP_200_OK

    outsider_client = APIClient()
    outsider_client.force_authenticate(outsider)
    response = outsider_client.get(
        f"/api/director/daily-summary-reports/{submit.data['id']}/",
        HTTP_X_ACTING_CONTEXT="director",
    )
    assert response.status_code == status.HTTP_404_NOT_FOUND
