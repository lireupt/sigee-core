from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import CandidateApplication, Internship, InternshipAssignment
from tests.helpers.director_scope import assign_director_to_course, ensure_class_group
from users.models import (
    CompanyProfile,
    CompanyCourse,
    Course,
    DirectorProfile,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    User,
)


def _mk_school_year(code="2025/2026"):
    return SchoolYear.objects.create(
        code=code,
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )


def _mk_company(course, slug="base"):
    company_user = User.objects.create_user(
        username=f"company_{slug}",
        email=f"{slug}@company.com",
        role="company",
        password="pass",
    )
    company = CompanyProfile.objects.create(
        user=company_user,
        nif=f"{400000000 + course.id:09d}",
        legal_name=f"Empresa {slug}",
        company_email=f"{slug}@company.com",
        contact_name="Contacto",
        contact_email="contacto@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    CompanyCourse.objects.create(company=company, course=course, is_active=True)
    return company


def _mk_director(course, slug="base"):
    user = User.objects.create_user(
        username=f"director_{slug}",
        email=f"director_{slug}@escola.example",
        role="director",
        password="pass",
    )
    DirectorProfile.objects.create(user=user)
    years = list(SchoolYear.objects.all().order_by("-starts_on"))
    if not years:
        years = [_mk_school_year()]
    for school_year in years:
        assign_director_to_course(
            user,
            course,
            school_year=school_year,
            curricular_year=2,
            class_group_code=f"2A-{course.code}-{school_year.code}",
            group_name=f"Grupo {slug}",
        )
    return user


def _mk_student(course, school_year, slug="base"):
    user = User.objects.create_user(
        username=f"student_{slug}",
        email=f"a{10000 + len(slug)}@escola.example",
        role="student",
        password="pass",
    )
    profile = StudentProfile.objects.create(
        user=user,
        student_number=f"{12000 + len(slug)}",
        course=course,
        curso=course.name,
    )
    cg_code = f"2A-{course.code}-{school_year.code}"
    cg = ensure_class_group(course, school_year=school_year, curricular_year=2, code=cg_code)
    StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=school_year,
        course=course,
        class_group=cg_code,
        class_group_ref=cg,
        curricular_year=2,
    )
    return user


def _mk_internship(course, company, status_value=Internship.STATUS_APPROVED):
    return Internship.objects.create(
        company=company,
        course=course,
        title=f"Estágio {course.code}",
        description="Descrição",
        slots=2,
        location="Cidade Exemplo",
        status=status_value,
        start_date=timezone.now().date() - timedelta(days=1),
        end_date=timezone.now().date() + timedelta(days=30),
    )


@pytest.mark.django_db
def test_student_can_apply_to_scoped_internship():
    year = _mk_school_year()
    course = Course.objects.create(name="TIS", code="TIS")
    company = _mk_company(course, "tis")
    internship = _mk_internship(course, company)
    student = _mk_student(course, year, "tis")

    client = APIClient()
    client.force_authenticate(user=student)
    response = client.post("/api/applications/", {"internship_offer": str(internship.id)}, format="json")

    assert response.status_code == status.HTTP_201_CREATED
    assert response.data["status"] == CandidateApplication.STATUS_APPLIED
    assert str(response.data["internship_offer"]) == str(internship.id)


@pytest.mark.django_db
def test_student_application_rejects_duplicate_for_same_offer_and_year():
    year = _mk_school_year()
    course = Course.objects.create(name="TUR", code="TUR")
    company = _mk_company(course, "tur")
    internship = _mk_internship(course, company)
    student = _mk_student(course, year, "tur")
    CandidateApplication.objects.create(student=student, internship_offer=internship, school_year=year)

    client = APIClient()
    client.force_authenticate(user=student)
    response = client.post("/api/applications/", {"internship_offer": str(internship.id)}, format="json")

    assert response.status_code == status.HTTP_409_CONFLICT


@pytest.mark.django_db
def test_director_can_shortlist_candidate_and_create_assignment_from_shortlist():
    year = _mk_school_year()
    course = Course.objects.create(name="Restauração", code="RES")
    company = _mk_company(course, "res")
    internship = _mk_internship(course, company)
    director = _mk_director(course, "res")
    student = _mk_student(course, year, "res")
    application = CandidateApplication.objects.create(
        student=student,
        internship_offer=internship,
        school_year=year,
        status=CandidateApplication.STATUS_APPLIED,
    )

    client = APIClient()
    client.force_authenticate(user=director)

    shortlist = client.patch(
        f"/api/applications/{application.id}/",
        {"status": CandidateApplication.STATUS_SHORTLISTED},
        format="json",
    )
    assert shortlist.status_code == status.HTTP_200_OK
    application.refresh_from_db()
    assert application.status == CandidateApplication.STATUS_SHORTLISTED

    create_assignment = client.post(
        "/api/assignments/",
        {"application_id": application.id},
        format="json",
    )
    assert create_assignment.status_code == status.HTTP_201_CREATED
    assignment = InternshipAssignment.objects.get(pk=create_assignment.data["id"])
    assert assignment.enrollment.school_year_id == year.id
    assert assignment.enrollment.course_id == course.id


@pytest.mark.django_db
def test_director_cannot_transition_application_outside_scope():
    year = _mk_school_year()
    scoped_course = Course.objects.create(name="TIS", code="TIS")
    foreign_course = Course.objects.create(name="TUR", code="TUR")
    company = _mk_company(foreign_course, "foreign")
    internship = _mk_internship(foreign_course, company)
    director = _mk_director(scoped_course, "scoped")
    student = _mk_student(foreign_course, year, "foreign")
    application = CandidateApplication.objects.create(
        student=student,
        internship_offer=internship,
        school_year=year,
    )

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.patch(
        f"/api/applications/{application.id}/",
        {"status": CandidateApplication.STATUS_SHORTLISTED},
        format="json",
    )

    assert response.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_application_detail_requires_matching_school_year_context():
    active = _mk_school_year("2025/2026")
    previous = SchoolYear.objects.create(
        code="2024/2025",
        starts_on="2024-09-01",
        ends_on="2025-08-31",
        status=SchoolYear.STATUS_CLOSED,
    )
    course = Course.objects.create(name="TSI", code="TSI")
    company = _mk_company(course, "multi")
    internship = _mk_internship(course, company)
    director = _mk_director(course, "multi")
    student_active = _mk_student(course, active, "multi_active")
    student_previous = _mk_student(course, previous, "multi_previous")
    active_application = CandidateApplication.objects.create(
        student=student_active,
        internship_offer=internship,
        school_year=active,
        status=CandidateApplication.STATUS_APPLIED,
    )
    previous_application = CandidateApplication.objects.create(
        student=student_previous,
        internship_offer=internship,
        school_year=previous,
        status=CandidateApplication.STATUS_APPLIED,
    )

    client = APIClient()
    client.force_authenticate(user=director)

    blocked = client.get(f"/api/applications/{previous_application.id}/")
    assert blocked.status_code == status.HTTP_404_NOT_FOUND

    allowed_previous = client.get(f"/api/applications/{previous_application.id}/", {"school_year": previous.code})
    assert allowed_previous.status_code == status.HTTP_200_OK
    assert str(allowed_previous.data["id"]) == str(previous_application.id)

    allowed_active = client.get(f"/api/applications/{active_application.id}/")
    assert allowed_active.status_code == status.HTTP_200_OK
    assert str(allowed_active.data["id"]) == str(active_application.id)


@pytest.mark.django_db
def test_assignment_creation_from_application_requires_shortlisted_status():
    year = _mk_school_year()
    course = Course.objects.create(name="Design", code="DSG")
    company = _mk_company(course, "design")
    internship = _mk_internship(course, company)
    director = _mk_director(course, "design")
    student = _mk_student(course, year, "design")
    application = CandidateApplication.objects.create(
        student=student,
        internship_offer=internship,
        school_year=year,
        status=CandidateApplication.STATUS_APPLIED,
    )

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.post("/api/assignments/", {"application_id": application.id}, format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "shortlist" in str(response.data).lower()


@pytest.mark.django_db
def test_operational_applications_list_is_scoped_and_returns_assignment_linkage():
    year = _mk_school_year()
    scoped_course = Course.objects.create(name="TIS", code="TIS")
    foreign_course = Course.objects.create(name="TUR", code="TUR")
    director = _mk_director(scoped_course, "scope")
    scoped_company = _mk_company(scoped_course, "scope")
    foreign_company = _mk_company(foreign_course, "foreign-scope")
    scoped_internship = _mk_internship(scoped_course, scoped_company)
    foreign_internship = _mk_internship(foreign_course, foreign_company)

    scoped_student = _mk_student(scoped_course, year, "scope")
    foreign_student = _mk_student(foreign_course, year, "foreign-scope")
    scoped_application = CandidateApplication.objects.create(
        student=scoped_student,
        internship_offer=scoped_internship,
        school_year=year,
        status=CandidateApplication.STATUS_SHORTLISTED,
    )
    CandidateApplication.objects.create(
        student=foreign_student,
        internship_offer=foreign_internship,
        school_year=year,
        status=CandidateApplication.STATUS_APPLIED,
    )
    assignment_response = InternshipAssignment.objects.create(
        internship=scoped_internship,
        enrollment=StudentEnrollment.objects.get(student_profile=scoped_student.student_profile, school_year=year),
        proposed_by=director,
        status=InternshipAssignment.STATUS_PROPOSED,
    )

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.get("/api/applications/", {"school_year": year.code})

    assert response.status_code == status.HTTP_200_OK
    results = response.data["results"]
    assert len(results) == 1
    row = results[0]
    assert row["id"] == scoped_application.id
    assert row["course_id"] == scoped_course.id
    assert str(row["assignment_id"]) == str(assignment_response.id)
    assert row["assignment_status"] == InternshipAssignment.STATUS_PROPOSED


@pytest.mark.django_db
def test_operational_applications_filters_by_status_and_course():
    year = _mk_school_year()
    course_a = Course.objects.create(name="TIS", code="TIS")
    course_b = Course.objects.create(name="TUR", code="TUR")
    director = _mk_director(course_a, "filters")
    company_a = _mk_company(course_a, "filters-a")
    company_b = _mk_company(course_b, "filters-b")
    internship_a = _mk_internship(course_a, company_a)
    internship_b = _mk_internship(course_b, company_b)
    student_a = _mk_student(course_a, year, "filters-a")
    student_b = _mk_student(course_b, year, "filters-b")
    CandidateApplication.objects.create(
        student=student_a,
        internship_offer=internship_a,
        school_year=year,
        status=CandidateApplication.STATUS_REJECTED,
    )
    CandidateApplication.objects.create(
        student=student_b,
        internship_offer=internship_b,
        school_year=year,
        status=CandidateApplication.STATUS_APPLIED,
    )

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.get(
        "/api/applications/",
        {"school_year": year.code, "status": CandidateApplication.STATUS_REJECTED, "course": course_a.id},
    )

    assert response.status_code == status.HTTP_200_OK
    results = response.data["results"]
    assert len(results) == 1
    assert results[0]["status"] == CandidateApplication.STATUS_REJECTED
    assert results[0]["course_id"] == course_a.id


@pytest.mark.django_db
def test_student_applications_list_returns_only_own_rows():
    year = _mk_school_year()
    course = Course.objects.create(name="Marketing", code="MKT")
    company = _mk_company(course, "mkt")
    internship = _mk_internship(course, company)
    student_a = _mk_student(course, year, "student-a")
    student_b = _mk_student(course, year, "student-b")
    own_application = CandidateApplication.objects.create(
        student=student_a,
        internship_offer=internship,
        school_year=year,
        status=CandidateApplication.STATUS_APPLIED,
    )
    CandidateApplication.objects.create(
        student=student_b,
        internship_offer=internship,
        school_year=year,
        status=CandidateApplication.STATUS_SHORTLISTED,
    )

    client = APIClient()
    client.force_authenticate(user=student_a)
    response = client.get("/api/applications/")

    assert response.status_code == status.HTTP_200_OK
    results = response.data["results"]
    assert len(results) == 1
    assert results[0]["id"] == own_application.id


@pytest.mark.django_db
def test_student_can_withdraw_own_applied_application():
    year = _mk_school_year()
    course = Course.objects.create(name="Eletrónica", code="ELE")
    company = _mk_company(course, "withdraw")
    internship = _mk_internship(course, company)
    student = _mk_student(course, year, "withdraw")
    application = CandidateApplication.objects.create(
        student=student,
        internship_offer=internship,
        school_year=year,
        status=CandidateApplication.STATUS_APPLIED,
    )

    client = APIClient()
    client.force_authenticate(user=student)
    response = client.patch(
        f"/api/applications/{application.id}/",
        {"status": CandidateApplication.STATUS_WITHDRAWN},
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    application.refresh_from_db()
    assert application.status == CandidateApplication.STATUS_WITHDRAWN


@pytest.mark.django_db
def test_student_cannot_withdraw_shortlisted_application():
    year = _mk_school_year()
    course = Course.objects.create(name="Mecânica", code="MEC")
    company = _mk_company(course, "shortlisted")
    internship = _mk_internship(course, company)
    student = _mk_student(course, year, "shortlisted")
    application = CandidateApplication.objects.create(
        student=student,
        internship_offer=internship,
        school_year=year,
        status=CandidateApplication.STATUS_SHORTLISTED,
    )

    client = APIClient()
    client.force_authenticate(user=student)
    response = client.patch(
        f"/api/applications/{application.id}/",
        {"status": CandidateApplication.STATUS_WITHDRAWN},
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_student_cannot_withdraw_application_that_already_has_assignment():
    year = _mk_school_year()
    course = Course.objects.create(name="Multimédia", code="MLT")
    company = _mk_company(course, "assigned")
    internship = _mk_internship(course, company)
    director = _mk_director(course, "assigned")
    student = _mk_student(course, year, "assigned")
    application = CandidateApplication.objects.create(
        student=student,
        internship_offer=internship,
        school_year=year,
        status=CandidateApplication.STATUS_APPLIED,
    )
    InternshipAssignment.objects.create(
        internship=internship,
        enrollment=StudentEnrollment.objects.get(student_profile=student.student_profile, school_year=year),
        proposed_by=director,
        status=InternshipAssignment.STATUS_PROPOSED,
    )

    client = APIClient()
    client.force_authenticate(user=student)
    response = client.patch(
        f"/api/applications/{application.id}/",
        {"status": CandidateApplication.STATUS_WITHDRAWN},
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "atribuição" in str(response.data).lower() or "atribuicao" in str(response.data).lower()


@pytest.mark.django_db
def test_student_cannot_withdraw_another_students_application():
    year = _mk_school_year()
    course = Course.objects.create(name="Gestão", code="GST")
    company = _mk_company(course, "owner")
    internship = _mk_internship(course, company)
    owner = _mk_student(course, year, "owner")
    other = _mk_student(course, year, "other-owner")
    application = CandidateApplication.objects.create(
        student=owner,
        internship_offer=internship,
        school_year=year,
        status=CandidateApplication.STATUS_APPLIED,
    )

    client = APIClient()
    client.force_authenticate(user=other)
    response = client.patch(
        f"/api/applications/{application.id}/",
        {"status": CandidateApplication.STATUS_WITHDRAWN},
        format="json",
    )

    assert response.status_code == status.HTTP_404_NOT_FOUND
