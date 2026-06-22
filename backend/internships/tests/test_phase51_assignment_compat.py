from datetime import date, timedelta

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import Internship, InternshipAssignment, TimesheetEntry
from tests.helpers.director_scope import assign_director_to_course, ensure_class_group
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


@pytest.mark.django_db
def test_assignment_payload_keeps_student_display_fields_after_legacy_removal():
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="TIS", code="TIS")
    director = User.objects.create_user(username="dir51", email="dir51@escola.example", role="director", password="pass")
    DirectorProfile.objects.create(user=director)
    assign_director_to_course(
        director,
        course,
        school_year=school_year,
        curricular_year=2,
        class_group_code=f"2A-{course.code}",
    )
    student = User.objects.create_user(
        username="stud51",
        email="stud51@escola.example",
        role="student",
        password="pass",
        first_name="Ana",
        last_name="Silva",
    )
    StudentProfile.objects.create(user=student, course=course, curso=course.name, school_year=school_year.code)
    company_user = User.objects.create_user(username="comp51", email="comp51@company.com", role="company", password="pass")
    company = CompanyProfile.objects.create(
        user=company_user,
        nif="919191919",
        legal_name="ACME",
        company_email="comp51@company.com",
        contact_name="Contact",
        contact_email="contact@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    CompanyCourse.objects.create(company=company, course=course, is_active=True)
    internship = Internship.objects.create(
        company=company,
        course=course,
        title="Stage 51",
        description="Desc",
        slots=1,
        location="Porto",
        status=Internship.STATUS_APPROVED,
        start_date=timezone.localdate(),
        end_date=timezone.localdate() + timedelta(days=10),
    )

    client = APIClient()
    client.force_authenticate(director)
    resp = client.post(f"/api/internships/{internship.id}/assign/", {"student_id": student.id}, format="json")
    assert resp.status_code == status.HTTP_201_CREATED
    payload = resp.data
    assert payload["student"] == student.id
    assert payload["student_email"] == "stud51@escola.example"
    assert "Ana" in payload["student_label"]
    assert payload["academic_year"] == "2025/2026"
    assert payload["internship"]["title"] == "Stage 51"


@pytest.mark.django_db
def test_timesheet_payload_academic_year_is_derived_from_assignment_enrollment():
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="ENG", code="ENG")
    director = User.objects.create_user(username="dir52", email="dir52@escola.example", role="director", password="pass")
    student = User.objects.create_user(username="stud52", email="stud52@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name, school_year=school_year.code)
    enrollment = StudentEnrollment.objects.create(student_profile=profile, school_year=school_year, course=course)
    company_user = User.objects.create_user(username="comp52", email="comp52@company.com", role="company", password="pass")
    company = CompanyProfile.objects.create(
        user=company_user,
        nif="929292929",
        legal_name="ACME",
        company_email="comp52@company.com",
        contact_name="Contact",
        contact_email="contact@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    internship = Internship.objects.create(
        company=company,
        course=course,
        title="Stage 52",
        description="Desc",
        slots=1,
        location="Porto",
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
    TimesheetEntry.objects.create(
        internship=internship,
        student=student,
        academic_year="1999/2000",
        date=timezone.localdate(),
        start_time="09:00",
        end_time="10:00",
        break_minutes=0,
        total_minutes=60,
    )

    client = APIClient()
    client.force_authenticate(student)
    resp = client.get("/api/timesheets/")
    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["results"][0]["academic_year"] == "2025/2026"
