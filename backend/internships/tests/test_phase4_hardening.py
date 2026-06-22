from datetime import date, timedelta

import pytest
from django.db import IntegrityError
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import Internship, InternshipAssignment, TimesheetEntry
from tests.helpers.director_scope import assign_director_to_course
from users.models import (
    CompanyCourse,
    CompanyProfile,
    Course,
    DirectorProfile,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    User,
)


def _mk_school_year(code: str, status_value: str) -> SchoolYear:
    start = int(code.split("/")[0])
    return SchoolYear.objects.create(
        code=code,
        starts_on=date(start, 9, 1),
        ends_on=date(start + 1, 8, 31),
        status=status_value,
    )


def _mk_company(email: str, nif: str) -> CompanyProfile:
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


@pytest.mark.django_db
def test_unique_active_assignment_per_enrollment_blocks_second_accepted():
    year = _mk_school_year("2025/2026", SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="TIS", code="TIS")
    director = User.objects.create_user(username="dirc", email="dirc@escola.example", role="director", password="pass")
    student = User.objects.create_user(username="studc", email="studc@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
    enrollment = StudentEnrollment.objects.create(student_profile=profile, school_year=year, course=course)
    company = _mk_company("compc@company.com", "555555555")
    internship_a = Internship.objects.create(company=company, course=course, title="A", description="D", slots=1, location="PT")
    internship_b = Internship.objects.create(company=company, course=course, title="B", description="D", slots=1, location="PT")

    InternshipAssignment.objects.create(
        internship=internship_a,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    with pytest.raises(IntegrityError):
        InternshipAssignment.objects.create(
            internship=internship_b,
            enrollment=enrollment,
            proposed_by=director,
            status=InternshipAssignment.STATUS_ACCEPTED,
        )


@pytest.mark.django_db
def test_unique_active_assignment_per_enrollment_allows_non_active_states():
    year = _mk_school_year("2025/2026", SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="ENG", code="ENG")
    director = User.objects.create_user(username="dird", email="dird@escola.example", role="director", password="pass")
    student = User.objects.create_user(username="studd", email="studd@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
    enrollment = StudentEnrollment.objects.create(student_profile=profile, school_year=year, course=course)
    company = _mk_company("compd@company.com", "666666666")
    internship = Internship.objects.create(company=company, course=course, title="C", description="D", slots=1, location="PT")

    InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_DECLINED,
    )
    InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_CANCELLED,
    )


@pytest.mark.django_db
def test_assign_blocked_for_closed_school_year():
    closed_year = _mk_school_year("2025/2026", SchoolYear.STATUS_CLOSED)
    course = Course.objects.create(name="MEC", code="MEC")
    director = User.objects.create_user(username="dirx", email="dirx@escola.example", role="director", password="pass")
    DirectorProfile.objects.create(user=director)
    assign_director_to_course(
        director,
        course,
        school_year=closed_year,
        curricular_year=2,
        class_group_code=f"2A-{course.code}",
    )
    student = User.objects.create_user(username="studx", email="studx@escola.example", role="student", password="pass")
    StudentProfile.objects.create(user=student, course=course, curso=course.name)
    company = _mk_company("compx@company.com", "777777777")
    CompanyCourse.objects.create(company=company, course=course, is_active=True)
    internship = Internship.objects.create(
        company=company,
        course=course,
        title="Closed Assign",
        description="D",
        slots=1,
        location="PT",
        status=Internship.STATUS_APPROVED,
        start_date=date(2025, 10, 1),
        end_date=date(2025, 12, 31),
    )

    client = APIClient()
    client.force_authenticate(director)
    resp = client.post(f"/api/internships/{internship.id}/assign/", {"student_id": student.id}, format="json")
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "school_year" in resp.data.get("error", {}).get("fields", {})


@pytest.mark.django_db
def test_timesheet_create_blocked_for_closed_school_year():
    closed_year = _mk_school_year("2025/2026", SchoolYear.STATUS_CLOSED)
    course = Course.objects.create(name="ARC", code="ARC")
    director = User.objects.create_user(username="diry", email="diry@escola.example", role="director", password="pass")
    student = User.objects.create_user(username="study", email="study@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
    enrollment = StudentEnrollment.objects.create(student_profile=profile, school_year=closed_year, course=course)
    company = _mk_company("compy@company.com", "888888888")
    internship = Internship.objects.create(
        company=company,
        course=course,
        title="Closed Hours",
        description="D",
        slots=1,
        location="PT",
        status=Internship.STATUS_ACTIVE,
        start_date=timezone.localdate() - timedelta(days=2),
        end_date=timezone.localdate() + timedelta(days=2),
    )
    InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )

    client = APIClient()
    client.force_authenticate(student)
    payload = {
        "internship": str(internship.id),
        "date": timezone.localdate(),
        "start_time": "09:00",
        "end_time": "10:00",
        "break_minutes": 0,
        "notes": "n",
    }
    resp = client.post("/api/timesheets/", payload, format="json")
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "school_year" in resp.data.get("error", {}).get("fields", {})


@pytest.mark.django_db
def test_timesheet_create_requires_accepted_assignment():
    year = _mk_school_year("2025/2026", SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="TIM", code="TIM")
    student = User.objects.create_user(username="studz", email="studz@escola.example", role="student", password="pass")
    StudentProfile.objects.create(user=student, course=course, curso=course.name)
    company = _mk_company("compz@company.com", "999999999")
    internship = Internship.objects.create(
        company=company,
        course=course,
        title="No Assignment",
        description="D",
        slots=1,
        location="PT",
        status=Internship.STATUS_ACTIVE,
        start_date=timezone.localdate() - timedelta(days=2),
        end_date=timezone.localdate() + timedelta(days=2),
    )

    client = APIClient()
    client.force_authenticate(student)
    payload = {
        "internship": str(internship.id),
        "date": timezone.localdate(),
        "start_time": "09:00",
        "end_time": "10:00",
        "break_minutes": 0,
        "academic_year": year.code,
    }
    resp = client.post("/api/timesheets/", payload, format="json")
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "assignment" in resp.data.get("error", {}).get("fields", {})


@pytest.mark.django_db
def test_timesheet_update_blocked_without_accepted_assignment():
    year = _mk_school_year("2025/2026", SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="UPD", code="UPD")
    director = User.objects.create_user(username="diru", email="diru@escola.example", role="director", password="pass")
    student = User.objects.create_user(username="studu", email="studu@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
    enrollment = StudentEnrollment.objects.create(student_profile=profile, school_year=year, course=course)
    company = _mk_company("compu@company.com", "121212121")
    internship = Internship.objects.create(
        company=company,
        course=course,
        title="Update Block",
        description="D",
        slots=1,
        location="PT",
        status=Internship.STATUS_ACTIVE,
        start_date=timezone.localdate() - timedelta(days=2),
        end_date=timezone.localdate() + timedelta(days=2),
    )
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    entry = TimesheetEntry.objects.create(
        internship=internship,
        student=student,
        academic_year=year.code,
        date=timezone.localdate(),
        start_time="09:00",
        end_time="10:00",
        break_minutes=0,
        total_minutes=60,
    )
    assignment.status = InternshipAssignment.STATUS_CANCELLED
    assignment.save(update_fields=["status"])

    client = APIClient()
    client.force_authenticate(student)
    resp = client.patch(
        f"/api/timesheets/{entry.id}/",
        {"notes": "edited"},
        format="json",
    )
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "assignment" in resp.data.get("error", {}).get("fields", {})
