from datetime import date, timedelta

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import CandidateApplication, Internship, InternshipAssignment, TimesheetEntry
from users.models import (
    CompanyCourse,
    CompanyProfile,
    Course,
    ClassGroup,
    CurricularYear,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupCourseDirectorAssignment,
    OperationalGroupMembership,
    SchoolResponsibility,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    User,
)


def _mk_school_year(code, start, end, status_value):
    return SchoolYear.objects.create(code=code, starts_on=start, ends_on=end, status=status_value)


def _mk_company(course, slug):
    user = User.objects.create_user(
        username=f"company_{slug}",
        email=f"{slug}@company.com",
        role="company",
        password="pass",
    )
    profile = CompanyProfile.objects.create(
        user=user,
        nif=f"{800000000 + sum(ord(ch) for ch in slug):09d}",
        legal_name=f"Empresa {slug}",
        company_email=f"{slug}@company.com",
        contact_name="Contacto",
        contact_email="contacto@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    CompanyCourse.objects.create(company=profile, course=course, is_active=True)
    return profile


def _mk_internship(company, course, school_year, title, required_minutes=600):
    return Internship.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        title=title,
        description="Descricao",
        slots=5,
        location="Cidade Exemplo",
        status=Internship.STATUS_ACTIVE,
        required_total_minutes=required_minutes,
        start_date=timezone.localdate() - timedelta(days=30),
        end_date=timezone.localdate() + timedelta(days=30),
    )


def _mk_student(course, school_year, slug):
    from tests.helpers.director_scope import ensure_class_group

    user = User.objects.create_user(
        username=f"student_{slug}",
        email=f"student_{slug}@escola.example",
        role="student",
        password="pass",
        first_name="Ana",
        last_name=slug.title(),
    )
    profile = StudentProfile.objects.create(user=user, course=course, curso=course.name)
    cg = ensure_class_group(course, school_year=school_year, curricular_year=3, code=f"12A-{course.code}-{school_year.code}")
    return StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=school_year,
        course=course,
        class_group=cg.code,
        class_group_ref=cg,
        curricular_year=3,
        status=StudentEnrollment.STATUS_ENROLLED,
    )


def _mk_director_group(director, school_year, *courses):
    from tests.helpers.director_scope import assign_director_to_course

    last = None
    for course in courses:
        last = assign_director_to_course(
            director,
            course,
            school_year=school_year,
            curricular_year=3,
            class_group_code=f"12A-{course.code}-{school_year.code}",
            group_name=f"Grupo diretor {director.username} {school_year.code}",
        )
    return last.group_course.group if last else None


@pytest.mark.django_db
def test_operational_dashboard_requires_director_or_super_director():
    year = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    director = User.objects.create_user(username="dir_dash", email="dir_dash@escola.example", role="director", password="pass")
    course = Course.objects.create(name="TIS", code="TIS")
    _mk_director_group(director, year, course)
    super_director = User.objects.create_user(
        username="sup_dash",
        email="sup_dash@escola.example",
        role="super_director",
        password="pass",
    )
    group = OperationalGroup.objects.create(name="Grupo Dash", is_active=True)
    OperationalGroupMembership.objects.create(
        group=group,
        user=super_director,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    OperationalGroupCourse.objects.create(group=group, course=course)
    student = User.objects.create_user(username="stud_dash", email="stud_dash@escola.example", role="student", password="pass")

    client = APIClient()

    client.force_authenticate(director)
    assert client.get("/api/dashboard/operations/", {"school_year": year.code}).status_code == status.HTTP_200_OK

    client.force_authenticate(super_director)
    assert client.get("/api/dashboard/operations/", {"school_year": year.code}).status_code == status.HTTP_200_OK

    client.force_authenticate(student)
    assert client.get("/api/dashboard/operations/", {"school_year": year.code}).status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_operational_dashboard_director_without_operational_scope_returns_controlled_empty_state():
    year = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    director = User.objects.create_user(
        username="dir_no_scope",
        email="dir_no_scope@escola.example",
        role="director",
        password="pass",
    )

    client = APIClient()
    client.force_authenticate(director)
    response = client.get("/api/dashboard/operations/", {"school_year": "2025/2026"})

    assert response.status_code == status.HTTP_200_OK
    assert response.data["requires_scope"] is True
    assert response.data["scope"]["has_operational_scope"] is False
    assert response.data["scope"]["course_count"] == 0
    assert response.data["students"]["total"] == 0
    assert "âmbito operacional" in response.data["message"]


@pytest.mark.django_db
def test_operational_dashboard_director_with_scope_but_without_assignments_returns_zero_metrics():
    year = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="Informática", code="INF")
    director = User.objects.create_user(
        username="dir_empty_scope",
        email="dir_empty_scope@escola.example",
        role="director",
        password="pass",
    )
    _mk_director_group(director, year, course)

    client = APIClient()
    client.force_authenticate(director)
    response = client.get("/api/dashboard/operations/", {"school_year": "2025/2026"})

    assert response.status_code == status.HTTP_200_OK
    assert response.data.get("requires_scope") is False
    assert response.data["scope"]["has_operational_scope"] is True
    assert response.data["scope"]["course_count"] == 1
    assert response.data["students"]["total"] == 0
    assert response.data["assignments"]["accepted"] == 0
    assert response.data["by_course"][0]["course_code"] == "INF"


@pytest.mark.django_db
def test_operational_dashboard_dual_context_user_with_class_group_scope_handles_encoded_school_year():
    year = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="Informática", code="INF")
    curricular_year, _ = CurricularYear.objects.get_or_create(
        value=3,
        defaults={"label": "3.º ano", "ordering": 3},
    )
    class_group = ClassGroup.objects.create(
        school_year=year,
        course=course,
        curricular_year=3,
        code="12I",
        label="12.º I",
    )
    user = User.objects.create_user(
        username="dual_context",
        email="dual_context@escola.example",
        role="super_director",
        password="pass",
        preferred_staff_context=SchoolResponsibility.RESPONSIBILITY_DIRECTOR,
    )
    SchoolResponsibility.objects.create(
        user=user,
        responsibility=SchoolResponsibility.RESPONSIBILITY_SUPER_DIRECTOR,
        is_active=True,
    )
    SchoolResponsibility.objects.create(
        user=user,
        responsibility=SchoolResponsibility.RESPONSIBILITY_DIRECTOR,
        is_active=True,
    )
    group = OperationalGroup.objects.create(name="Informática", is_active=True)
    OperationalGroupMembership.objects.create(
        group=group,
        user=user,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    OperationalGroupMembership.objects.create(
        group=group,
        user=user,
        role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
    )
    group_course = OperationalGroupCourse.objects.create(group=group, course=course)
    OperationalGroupCourseDirectorAssignment.objects.create(
        group_course=group_course,
        curricular_year=curricular_year,
        class_group=class_group,
        director=user,
    )
    scoped_enrollment = _mk_student(course, year, "dual_scoped")
    scoped_enrollment.class_group_ref = class_group
    scoped_enrollment.class_group = class_group.code
    scoped_enrollment.curricular_year = 3
    scoped_enrollment.save(update_fields=["class_group_ref", "class_group", "curricular_year", "updated_at"])
    other_enrollment = _mk_student(course, year, "dual_other")
    other_enrollment.class_group = "12X"
    other_enrollment.curricular_year = 3
    other_enrollment.save(update_fields=["class_group", "curricular_year", "updated_at"])

    client = APIClient()
    client.force_authenticate(user)
    director_response = client.get(
        "/api/dashboard/operations/?school_year=2025%2F2026",
        HTTP_X_ACTING_CONTEXT="director",
    )
    super_response = client.get(
        "/api/dashboard/operations/?school_year=2025%2F2026",
        HTTP_X_ACTING_CONTEXT="super_director",
    )

    assert director_response.status_code == status.HTTP_200_OK
    assert director_response.data["scope"]["has_operational_scope"] is True
    assert director_response.data["students"]["total"] == 1
    assert director_response.data["attention"]["students_without_assignment_count"] == 1

    assert super_response.status_code == status.HTTP_200_OK
    assert super_response.data["scope"]["has_operational_scope"] is True
    assert super_response.data["students"]["total"] == 2


@pytest.mark.django_db
def test_operational_dashboard_returns_scoped_metrics_without_cross_course_or_cross_year_leakage():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    previous = _mk_school_year("2024/2025", date(2024, 9, 1), date(2025, 8, 31), SchoolYear.STATUS_CLOSED)
    course_a = Course.objects.create(name="TIS", code="TIS")
    course_b = Course.objects.create(name="TUR", code="TUR")

    director = User.objects.create_user(username="dir_scope", email="dir_scope@escola.example", role="director", password="pass")
    _mk_director_group(director, active, course_a)

    company_a = _mk_company(course_a, "scopea")
    company_b = _mk_company(course_b, "scopeb")

    internship_pending = _mk_internship(company_a, course_a, active, "Pending Internship")
    internship_near = _mk_internship(company_a, course_a, active, "Near Internship")
    internship_completed = _mk_internship(company_a, course_a, active, "Completed Internship")
    internship_proposed = _mk_internship(company_a, course_a, active, "Proposed Internship")
    internship_declined = _mk_internship(company_a, course_a, active, "Declined Internship")
    internship_cancelled = _mk_internship(company_a, course_a, active, "Cancelled Internship")
    foreign_internship = _mk_internship(company_b, course_b, active, "Foreign Internship")
    historical_internship = _mk_internship(company_a, course_a, previous, "Historical Internship")

    enrollment_unassigned = _mk_student(course_a, active, "unassigned")
    enrollment_pending = _mk_student(course_a, active, "pending")
    enrollment_near = _mk_student(course_a, active, "near")
    enrollment_completed = _mk_student(course_a, active, "completed")
    enrollment_proposed = _mk_student(course_a, active, "proposed")
    enrollment_declined = _mk_student(course_a, active, "declined")
    enrollment_cancelled = _mk_student(course_a, active, "cancelled")

    pending_assignment = InternshipAssignment.objects.create(
        internship=internship_pending,
        enrollment=enrollment_pending,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    near_assignment = InternshipAssignment.objects.create(
        internship=internship_near,
        enrollment=enrollment_near,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    completed_assignment = InternshipAssignment.objects.create(
        internship=internship_completed,
        enrollment=enrollment_completed,
        status=InternshipAssignment.STATUS_COMPLETED,
        company_classification=18,
        company_completion_confirmed=True,
        company_evaluated_at=timezone.now(),
    )
    InternshipAssignment.objects.create(
        internship=internship_proposed,
        enrollment=enrollment_proposed,
        status=InternshipAssignment.STATUS_PROPOSED,
    )
    InternshipAssignment.objects.create(
        internship=internship_declined,
        enrollment=enrollment_declined,
        status=InternshipAssignment.STATUS_DECLINED,
    )
    InternshipAssignment.objects.create(
        internship=internship_cancelled,
        enrollment=enrollment_cancelled,
        status=InternshipAssignment.STATUS_CANCELLED,
    )

    foreign_enrollment = _mk_student(course_b, active, "foreign")
    historical_enrollment = _mk_student(course_a, previous, "historical")
    InternshipAssignment.objects.create(
        internship=foreign_internship,
        enrollment=foreign_enrollment,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    InternshipAssignment.objects.create(
        internship=historical_internship,
        enrollment=historical_enrollment,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )

    TimesheetEntry.objects.create(
        internship=internship_pending,
        student=enrollment_pending.student_profile.user,
        academic_year=active.code,
        date=timezone.localdate() - timedelta(days=1),
        start_time="09:00",
        end_time="10:00",
        break_minutes=0,
        total_minutes=60,
        status=TimesheetEntry.STATUS_APPROVED,
    )
    TimesheetEntry.objects.create(
        internship=internship_near,
        student=enrollment_near.student_profile.user,
        academic_year=active.code,
        date=timezone.localdate() - timedelta(days=1),
        start_time="09:00",
        end_time="17:30",
        break_minutes=0,
        total_minutes=510,
        status=TimesheetEntry.STATUS_APPROVED,
    )

    CandidateApplication.objects.create(
        student=enrollment_pending.student_profile.user,
        internship_offer=internship_pending,
        school_year=active,
        status=CandidateApplication.STATUS_APPLIED,
    )
    CandidateApplication.objects.create(
        student=enrollment_near.student_profile.user,
        internship_offer=internship_near,
        school_year=active,
        status=CandidateApplication.STATUS_SHORTLISTED,
    )
    CandidateApplication.objects.create(
        student=enrollment_completed.student_profile.user,
        internship_offer=internship_completed,
        school_year=active,
        status=CandidateApplication.STATUS_REJECTED,
    )
    CandidateApplication.objects.create(
        student=enrollment_proposed.student_profile.user,
        internship_offer=internship_proposed,
        school_year=active,
        status=CandidateApplication.STATUS_WITHDRAWN,
    )
    CandidateApplication.objects.create(
        student=foreign_enrollment.student_profile.user,
        internship_offer=foreign_internship,
        school_year=active,
        status=CandidateApplication.STATUS_APPLIED,
    )
    CandidateApplication.objects.create(
        student=historical_enrollment.student_profile.user,
        internship_offer=historical_internship,
        school_year=previous,
        status=CandidateApplication.STATUS_APPLIED,
    )

    client = APIClient()
    client.force_authenticate(director)
    response = client.get("/api/dashboard/operations/")

    assert response.status_code == status.HTTP_200_OK
    assert response.data["scope"]["school_year"] == active.code
    assert response.data["scope"]["course_count"] == 1

    assert response.data["students"] == {
        "total": 7,
        "without_assignment": 4,
        "with_active_assignment": 2,
        "with_completed_assignment": 1,
    }
    assert response.data["applications"] == {
        "total": 4,
        "applied": 1,
        "shortlisted": 1,
        "rejected": 1,
        "withdrawn": 1,
    }
    assert response.data["assignments"] == {
        "proposed": 1,
        "accepted": 2,
        "declined": 1,
        "cancelled": 1,
        "completed": 1,
    }
    assert response.data["internships"] == {
        "total": 6,
        "with_candidates": 4,
        "with_assignments": 6,
        "active_companies_with_interns": 1,
    }
    assert response.data["timesheets"] == {
        "assignments_with_pending_progress": 1,
        "assignments_near_completion": 1,
        "completed_with_company_evaluation": 1,
    }
    assert response.data["attention"]["students_without_assignment_count"] == 4
    assert response.data["attention"]["assignments_with_pending_progress_count"] == 1
    assert response.data["attention"]["assignments_near_completion_count"] == 1
    assert len(response.data["attention"]["students_without_assignment_preview"]) == 4
    assert len(response.data["attention"]["assignments_with_pending_progress_preview"]) == 1
    assert len(response.data["attention"]["assignments_near_completion_preview"]) == 1
    assert response.data["by_course"][0]["course_code"] == "TIS"
    assert response.data["by_course"][0]["students_total"] == 7
    assert response.data["by_course"][0]["applications_total"] == 4


@pytest.mark.django_db
def test_operational_dashboard_counts_interrupted_students_as_without_assignment():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="TIS", code="TIS")

    director = User.objects.create_user(username="dir_interrupt", email="dir_interrupt@escola.example", role="director", password="pass")
    _mk_director_group(director, active, course)

    company = _mk_company(course, "interruptdash")
    internship = _mk_internship(company, course, active, "Interrupted Internship")

    enrollment_no_assignment = _mk_student(course, active, "gap_open")
    enrollment_interrupted = _mk_student(course, active, "gap_interrupted")
    enrollment_proposed = _mk_student(course, active, "gap_proposed")
    enrollment_accepted = _mk_student(course, active, "gap_accepted")

    InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment_interrupted,
        status=InternshipAssignment.STATUS_INTERRUPTED,
    )
    InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment_proposed,
        status=InternshipAssignment.STATUS_PROPOSED,
    )
    InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment_accepted,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )

    client = APIClient()
    client.force_authenticate(director)
    response = client.get("/api/dashboard/operations/")

    assert response.status_code == status.HTTP_200_OK
    assert response.data["students"]["without_assignment"] == 2
    assert response.data["attention"]["students_without_assignment_count"] == 2
    preview_emails = {row["student_email"] for row in response.data["attention"]["students_without_assignment_preview"]}
    assert "student_gap_open@escola.example" in preview_emails
    assert "student_gap_interrupted@escola.example" in preview_emails
    assert "student_gap_proposed@escola.example" not in preview_emails
    assert "student_gap_accepted@escola.example" not in preview_emails


def _extract_school_year_message(payload):
    fields = (payload.get("error") or {}).get("fields") or {}
    value = fields.get("school_year") or payload.get("school_year")
    if isinstance(value, list) and value:
        return str(value[0])
    return str(value or "")


@pytest.mark.django_db
def test_operational_dashboard_returns_400_with_actionable_message_when_no_active_year_exists():
    SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_PLANNED,
    )
    super_director = User.objects.create_user(
        username="sd_no_active",
        email="sd_no_active@escola.example",
        role="super_director",
        password="pass",
    )

    client = APIClient()
    client.force_authenticate(super_director)
    response = client.get("/api/dashboard/operations/")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    message = _extract_school_year_message(response.data)
    assert "Nenhum ano letivo está ativo" in message
    assert "activate_school_year" in message


@pytest.mark.django_db
def test_operational_dashboard_returns_400_with_setup_message_when_no_school_years_exist():
    super_director = User.objects.create_user(
        username="sd_empty",
        email="sd_empty@escola.example",
        role="super_director",
        password="pass",
    )

    client = APIClient()
    client.force_authenticate(super_director)
    response = client.get("/api/dashboard/operations/")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    message = _extract_school_year_message(response.data)
    assert "Nenhum ano letivo configurado" in message
    assert "--create" in message
