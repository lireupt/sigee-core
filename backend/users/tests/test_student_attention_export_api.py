from datetime import date, timedelta

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import Internship, InternshipAssignment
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


@pytest.mark.django_db
def test_student_list_unassigned_filter_and_csv_export_respect_scope():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    previous = _mk_school_year("2024/2025", date(2024, 9, 1), date(2025, 8, 31), SchoolYear.STATUS_CLOSED)
    course_a = Course.objects.create(name="TIS", code="TIS")
    course_b = Course.objects.create(name="TUR", code="TUR")
    director = _mk_director(course_a, active)
    company = _mk_company(course_a, "student-export")
    internship = Internship.objects.create(
        company=company,
        course=course_a,
        school_year=active,
        title="Estágio A",
        description="Descricao",
        slots=2,
        location="Cidade Exemplo",
        status=Internship.STATUS_APPROVED,
        required_total_minutes=600,
        start_date=timezone.localdate() - timedelta(days=5),
        end_date=timezone.localdate() + timedelta(days=30),
    )

    unassigned = _mk_student(course_a, active, "unassigned")
    assigned = _mk_student(course_a, active, "assigned")
    foreign = _mk_student(course_b, active, "foreign")
    historical = _mk_student(course_a, previous, "historical")
    InternshipAssignment.objects.create(internship=internship, enrollment=assigned, status=InternshipAssignment.STATUS_ACCEPTED)
    InternshipAssignment.objects.create(internship=internship, enrollment=historical, status=InternshipAssignment.STATUS_ACCEPTED)
    InternshipAssignment.objects.create(internship=internship, enrollment=foreign, status=InternshipAssignment.STATUS_ACCEPTED)

    client = APIClient()
    client.force_authenticate(director)

    response = client.get("/api/students/", {"has_assignment": "false", "school_year": active.code})
    assert response.status_code == status.HTTP_200_OK
    assert response.data["count"] == 1
    assert response.data["results"][0]["email"] == unassigned.student_profile.user.email

    export = client.get("/api/students/", {"has_assignment": "false", "school_year": active.code, "export": "csv"})
    assert export.status_code == status.HTTP_200_OK
    assert export["Content-Type"].startswith("text/csv")
    body = export.content.decode("utf-8")
    assert "student_unassigned@escola.example" in body
    assert "student_assigned@escola.example" not in body
    assert "student_foreign@escola.example" not in body
    assert "student_historical@escola.example" not in body


@pytest.mark.django_db
def test_student_list_unassigned_filter_includes_interrupted_students():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="TIS", code="TIS")
    director = _mk_director(course, active)
    company = _mk_company(course, "student-interrupted")
    internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=active,
        title="Estágio Interrompido",
        description="Descricao",
        slots=2,
        location="Cidade Exemplo",
        status=Internship.STATUS_APPROVED,
        required_total_minutes=600,
        start_date=timezone.localdate() - timedelta(days=5),
        end_date=timezone.localdate() + timedelta(days=30),
    )

    interrupted = _mk_student(course, active, "interrupted")
    proposed = _mk_student(course, active, "proposed")
    accepted = _mk_student(course, active, "accepted")

    InternshipAssignment.objects.create(
        internship=internship,
        enrollment=interrupted,
        status=InternshipAssignment.STATUS_INTERRUPTED,
    )
    InternshipAssignment.objects.create(
        internship=internship,
        enrollment=proposed,
        status=InternshipAssignment.STATUS_PROPOSED,
    )
    InternshipAssignment.objects.create(
        internship=internship,
        enrollment=accepted,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )

    client = APIClient()
    client.force_authenticate(director)

    response = client.get("/api/students/", {"has_assignment": "false", "school_year": active.code})
    assert response.status_code == status.HTTP_200_OK
    emails = {row["email"] for row in response.data["results"]}
    assert "student_interrupted@escola.example" in emails
    assert "student_proposed@escola.example" not in emails
    assert "student_accepted@escola.example" not in emails
