from datetime import timedelta

import pytest
from django.utils import timezone

from internships.models import Internship, InternshipAssignment
from users.models import CompanyProfile, Course, SchoolYear, StudentEnrollment, StudentProfile, User


@pytest.mark.django_db
def test_assignment_uses_enrollment_school_year_as_canonical_source():
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="TIS", code="TIS")
    student = User.objects.create_user(username="st_mig", email="st_mig@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
    enrollment = StudentEnrollment.objects.create(student_profile=profile, school_year=school_year, course=course)

    company_user = User.objects.create_user(username="comp_mig", email="comp_mig@company.com", role="company", password="pass")
    company = CompanyProfile.objects.create(
        user=company_user,
        nif="444444444",
        legal_name="ACME",
        company_email="comp_mig@company.com",
        contact_name="Contact",
        contact_email="contact@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    internship = Internship.objects.create(
        company=company,
        course=course,
        title="Stage Mig",
        description="Desc",
        slots=1,
        location="Porto",
        status=Internship.STATUS_APPROVED,
        start_date=timezone.now().date() - timedelta(days=1),
        end_date=timezone.now().date() + timedelta(days=30),
    )
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
    )
    assert assignment.enrollment_id == enrollment.id
    assert assignment.enrollment.school_year.code == "2025/2026"
