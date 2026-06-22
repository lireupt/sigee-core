from datetime import date, timedelta

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import CandidateApplication, Internship, InternshipAssignment, TimesheetEntry
from tests.helpers.director_scope import assign_director_to_course, ensure_class_group
from users.models import CompanyCourse, CompanyProfile, Course, DirectorProfile, SchoolYear, StudentEnrollment, StudentProfile, User


def _mk_school_year(code, start, end, status_value):
    return SchoolYear.objects.create(code=code, starts_on=start, ends_on=end, status=status_value)


def _mk_director(course, school_year):
    user = User.objects.create_user(username=f"dir_{course.code}", email=f"dir_{course.code}@escola.example", role="director", password="pass")
    DirectorProfile.objects.create(user=user)
    for year in SchoolYear.objects.all():
        assign_director_to_course(
            user,
            course,
            school_year=year,
            curricular_year=3,
            class_group_code=f"12A-{course.code}-{year.code}",
        )
    return user


def _mk_company(course, slug):
    user = User.objects.create_user(username=f"company_{slug}", email=f"{slug}@company.com", role="company", password="pass")
    profile = CompanyProfile.objects.create(
        user=user,
        nif=f"{810000000 + sum(ord(ch) for ch in slug):09d}",
        legal_name=f"Empresa {slug}",
        company_email=f"{slug}@company.com",
        contact_name="Contacto",
        contact_email="contacto@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    CompanyCourse.objects.create(company=profile, course=course, is_active=True)
    return profile


def _mk_student(course, school_year, slug):
    user = User.objects.create_user(
        username=f"student_{slug}",
        email=f"student_{slug}@escola.example",
        role="student",
        password="pass",
        first_name="Ana",
        last_name=slug.title(),
    )
    profile = StudentProfile.objects.create(user=user, course=course, curso=course.name)
    code = f"12A-{course.code}-{school_year.code}"
    cg = ensure_class_group(course, school_year=school_year, curricular_year=3, code=code)
    return StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=school_year,
        course=course,
        class_group=code,
        class_group_ref=cg,
        curricular_year=3,
        status=StudentEnrollment.STATUS_ENROLLED,
    )


def _mk_internship(company, course, school_year, title):
    return Internship.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        title=title,
        description="Descricao",
        slots=3,
        location="Cidade Exemplo",
        status=Internship.STATUS_APPROVED,
        required_total_minutes=600,
        start_date=timezone.localdate() - timedelta(days=10),
        end_date=timezone.localdate() + timedelta(days=40),
    )


@pytest.mark.django_db
def test_assignment_progress_filters_and_csv_export_respect_scope():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    previous = _mk_school_year("2024/2025", date(2024, 9, 1), date(2025, 8, 31), SchoolYear.STATUS_CLOSED)
    course_a = Course.objects.create(name="TIS", code="TIS")
    course_b = Course.objects.create(name="TUR", code="TUR")
    director = _mk_director(course_a, active)
    company_a = _mk_company(course_a, "progress-a")
    company_b = _mk_company(course_b, "progress-b")

    internship_low = _mk_internship(company_a, course_a, active, "Low")
    internship_near = _mk_internship(company_a, course_a, active, "Near")
    internship_foreign = _mk_internship(company_b, course_b, active, "Foreign")
    internship_historical = _mk_internship(company_a, course_a, previous, "Historical")

    low = _mk_student(course_a, active, "low")
    near = _mk_student(course_a, active, "near")
    foreign = _mk_student(course_b, active, "foreign")
    historical = _mk_student(course_a, previous, "historical")

    low_assignment = InternshipAssignment.objects.create(internship=internship_low, enrollment=low, status=InternshipAssignment.STATUS_ACCEPTED)
    near_assignment = InternshipAssignment.objects.create(internship=internship_near, enrollment=near, status=InternshipAssignment.STATUS_ACCEPTED)
    InternshipAssignment.objects.create(internship=internship_foreign, enrollment=foreign, status=InternshipAssignment.STATUS_ACCEPTED)
    InternshipAssignment.objects.create(internship=internship_historical, enrollment=historical, status=InternshipAssignment.STATUS_ACCEPTED)

    TimesheetEntry.objects.create(
        internship=internship_low,
        student=low.student_profile.user,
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
        student=near.student_profile.user,
        academic_year=active.code,
        date=timezone.localdate() - timedelta(days=1),
        start_time="09:00",
        end_time="17:30",
        break_minutes=0,
        total_minutes=510,
        status=TimesheetEntry.STATUS_APPROVED,
    )

    client = APIClient()
    client.force_authenticate(director)

    low_response = client.get("/api/assignments/", {"school_year": active.code, "progress": "low"})
    assert low_response.status_code == status.HTTP_200_OK
    assert low_response.data["count"] == 1
    assert low_response.data["results"][0]["id"] == str(low_assignment.id)

    near_response = client.get("/api/assignments/", {"school_year": active.code, "progress": "near_complete"})
    assert near_response.status_code == status.HTTP_200_OK
    assert near_response.data["count"] == 1
    assert near_response.data["results"][0]["id"] == str(near_assignment.id)

    export = client.get("/api/assignments/", {"school_year": active.code, "progress": "low", "export": "csv"})
    body = export.content.decode("utf-8")
    assert export.status_code == status.HTTP_200_OK
    assert "student_low@escola.example" in body
    assert "student_near@escola.example" not in body
    assert "student_foreign@escola.example" not in body
    assert "student_historical@escola.example" not in body


@pytest.mark.django_db
def test_applications_csv_export_respects_course_and_year_scope():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    previous = _mk_school_year("2024/2025", date(2024, 9, 1), date(2025, 8, 31), SchoolYear.STATUS_CLOSED)
    course_a = Course.objects.create(name="TIS", code="TIS")
    course_b = Course.objects.create(name="TUR", code="TUR")
    director = _mk_director(course_a, active)
    company_a = _mk_company(course_a, "app-a")
    company_b = _mk_company(course_b, "app-b")
    internship_a = _mk_internship(company_a, course_a, active, "Oferta A")
    internship_b = _mk_internship(company_b, course_b, active, "Oferta B")
    internship_old = _mk_internship(company_a, course_a, previous, "Oferta Old")
    student_a = _mk_student(course_a, active, "app-a")
    student_b = _mk_student(course_b, active, "app-b")
    student_old = _mk_student(course_a, previous, "app-old")

    CandidateApplication.objects.create(student=student_a.student_profile.user, internship_offer=internship_a, school_year=active, status=CandidateApplication.STATUS_APPLIED)
    CandidateApplication.objects.create(student=student_b.student_profile.user, internship_offer=internship_b, school_year=active, status=CandidateApplication.STATUS_APPLIED)
    CandidateApplication.objects.create(student=student_old.student_profile.user, internship_offer=internship_old, school_year=previous, status=CandidateApplication.STATUS_APPLIED)

    client = APIClient()
    client.force_authenticate(director)
    export = client.get("/api/applications/", {"school_year": active.code, "export": "csv"})
    body = export.content.decode("utf-8")

    assert export.status_code == status.HTTP_200_OK
    assert "student_app-a@escola.example" in body
    assert "student_app-b@escola.example" not in body
    assert "student_app-old@escola.example" not in body
