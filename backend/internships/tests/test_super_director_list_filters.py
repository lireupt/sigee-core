from datetime import date, time

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import Internship, InternshipAssignment, TimesheetEntry
from tests.helpers.director_scope import assign_director_to_course
from users.models import (
    CompanyProfile,
    Course,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    User,
)


def _mk_user(username, email, role):
    return User.objects.create_user(username=username, email=email, password="pass", role=role)


def _mk_company(user, nif, legal_name):
    return CompanyProfile.objects.create(
        user=user,
        nif=nif,
        legal_name=legal_name,
        company_email=f"{user.username}@company.pt",
        contact_name="Contact",
        contact_email=f"{user.username}.contact@company.pt",
        status=CompanyProfile.STATUS_APPROVED,
    )


def _link_super_director_to_courses(super_director, school_year, *courses):
    group = OperationalGroup.objects.create(
        name=f"Grupo {super_director.username}",
        is_active=True,
    )
    OperationalGroupMembership.objects.create(
        group=group,
        user=super_director,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    for course in courses:
        OperationalGroupCourse.objects.create(group=group, course=course)
    return group


def _link_director_to_courses(director, school_year, *courses):
    last = None
    for course in courses:
        last = assign_director_to_course(
            director,
            course,
            school_year=school_year,
            curricular_year=2,
            class_group_code=f"2A-{course.code}-{director.username}",
            group_name=f"Grupo {director.username}",
        )
    return last.group_course.group if last else None


@pytest.mark.django_db
def test_super_director_timesheets_support_status_course_company_and_search_filters():
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    super_director = _mk_user("sup", "sup@escola.example", "super_director")

    course_a = Course.objects.create(name="TGPSI", code="GPSI")
    course_b = Course.objects.create(name="TMEC", code="MEC")
    _link_super_director_to_courses(super_director, school_year, course_a, course_b)

    company_user_a = _mk_user("comp_a", "comp_a@example.com", "company")
    company_user_b = _mk_user("comp_b", "comp_b@example.com", "company")
    company_a = _mk_company(company_user_a, "509111111", "Acme Labs")
    company_b = _mk_company(company_user_b, "509222222", "Beta Works")

    student_a = _mk_user("stu_a", "a10001@escola.example", "student")
    student_b = _mk_user("stu_b", "a10002@escola.example", "student")
    profile_a = StudentProfile.objects.create(user=student_a, course=course_a)
    profile_b = StudentProfile.objects.create(user=student_b, course=course_b)
    enrollment_a = StudentEnrollment.objects.create(student_profile=profile_a, school_year=school_year, course=course_a)
    enrollment_b = StudentEnrollment.objects.create(student_profile=profile_b, school_year=school_year, course=course_b)

    internship_a = Internship.objects.create(
        company=company_a,
        course=course_a,
        title="Backend Internship",
        description="Internship A",
        status=Internship.STATUS_ACTIVE,
        start_date=date(2025, 10, 1),
        end_date=date(2026, 5, 31),
    )
    internship_b = Internship.objects.create(
        company=company_b,
        course=course_b,
        title="Mechanical Internship",
        description="Internship B",
        status=Internship.STATUS_ACTIVE,
        start_date=date(2025, 10, 1),
        end_date=date(2026, 5, 31),
    )

    InternshipAssignment.objects.create(
        internship=internship_a,
        enrollment=enrollment_a,
        status=InternshipAssignment.STATUS_ACCEPTED,
        proposed_by=super_director,
    )
    InternshipAssignment.objects.create(
        internship=internship_b,
        enrollment=enrollment_b,
        status=InternshipAssignment.STATUS_ACCEPTED,
        proposed_by=super_director,
    )

    TimesheetEntry.objects.create(
        internship=internship_a,
        student=student_a,
        academic_year=school_year.code,
        date=date(2025, 10, 10),
        start_time=time(9, 0),
        end_time=time(12, 0),
        total_minutes=180,
        status=TimesheetEntry.STATUS_SUBMITTED,
    )
    TimesheetEntry.objects.create(
        internship=internship_b,
        student=student_b,
        academic_year=school_year.code,
        date=date(2025, 10, 11),
        start_time=time(9, 0),
        end_time=time(12, 0),
        total_minutes=180,
        status=TimesheetEntry.STATUS_DRAFT,
    )

    client = APIClient()
    client.force_authenticate(super_director)

    by_status = client.get("/api/timesheets/", {"school_year": school_year.code, "status": "submitted"})
    assert by_status.status_code == status.HTTP_200_OK
    assert by_status.data["count"] == 1
    assert by_status.data["results"][0]["status"] == TimesheetEntry.STATUS_SUBMITTED

    by_course = client.get("/api/timesheets/", {"school_year": school_year.code, "course": str(course_b.id)})
    assert by_course.status_code == status.HTTP_200_OK
    assert by_course.data["count"] == 1
    assert str(by_course.data["results"][0]["internship"]) == str(internship_b.id)

    by_company = client.get("/api/timesheets/", {"school_year": school_year.code, "company": str(company_a.uuid)})
    assert by_company.status_code == status.HTTP_200_OK
    assert by_company.data["count"] == 1
    assert str(by_company.data["results"][0]["internship"]) == str(internship_a.id)

    by_search = client.get("/api/timesheets/", {"school_year": school_year.code, "search": "Acme"})
    assert by_search.status_code == status.HTTP_200_OK
    assert by_search.data["count"] == 1
    assert str(by_search.data["results"][0]["internship"]) == str(internship_a.id)


@pytest.mark.django_db
def test_super_director_assignments_support_search_and_course_filters():
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    super_director = _mk_user("sup2", "sup2@escola.example", "super_director")

    course_a = Course.objects.create(name="Programacao", code="PRG")
    course_b = Course.objects.create(name="Eletronica", code="ELT")
    _link_super_director_to_courses(super_director, school_year, course_a, course_b)

    company_user = _mk_user("comp_x", "comp_x@example.com", "company")
    company = _mk_company(company_user, "509333333", "Gamma Systems")

    student_a = _mk_user("stu_a2", "a20001@escola.example", "student")
    student_b = _mk_user("stu_b2", "a20002@escola.example", "student")
    profile_a = StudentProfile.objects.create(user=student_a, course=course_a)
    profile_b = StudentProfile.objects.create(user=student_b, course=course_b)
    enrollment_a = StudentEnrollment.objects.create(student_profile=profile_a, school_year=school_year, course=course_a)
    enrollment_b = StudentEnrollment.objects.create(student_profile=profile_b, school_year=school_year, course=course_b)

    internship_a = Internship.objects.create(
        company=company,
        course=course_a,
        title="Python Backend",
        description="Assignment A",
        status=Internship.STATUS_APPROVED,
    )
    internship_b = Internship.objects.create(
        company=company,
        course=course_b,
        title="Electronics Lab",
        description="Assignment B",
        status=Internship.STATUS_APPROVED,
    )

    assignment_a = InternshipAssignment.objects.create(
        internship=internship_a,
        enrollment=enrollment_a,
        status=InternshipAssignment.STATUS_PROPOSED,
        proposed_by=super_director,
    )
    InternshipAssignment.objects.create(
        internship=internship_b,
        enrollment=enrollment_b,
        status=InternshipAssignment.STATUS_PROPOSED,
        proposed_by=super_director,
    )

    client = APIClient()
    client.force_authenticate(super_director)

    by_course = client.get("/api/assignments/", {"school_year": school_year.code, "course": str(course_a.id)})
    assert by_course.status_code == status.HTTP_200_OK
    assert by_course.data["count"] == 1
    assert by_course.data["results"][0]["id"] == str(assignment_a.id)

    by_search = client.get("/api/assignments/", {"school_year": school_year.code, "search": "Python"})
    assert by_search.status_code == status.HTTP_200_OK
    assert by_search.data["count"] == 1
    assert by_search.data["results"][0]["id"] == str(assignment_a.id)


@pytest.mark.django_db
def test_super_director_companies_search_is_server_side_and_paginated():
    super_director = _mk_user("sup3", "sup3@escola.example", "super_director")
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Gestao", code="GST")
    _link_super_director_to_courses(super_director, school_year, course)
    comp_user_1 = _mk_user("comp1", "comp1@example.com", "company")
    comp_user_2 = _mk_user("comp2", "comp2@example.com", "company")
    company_1 = _mk_company(comp_user_1, "509444444", "Omega Consulting")
    company_2 = _mk_company(comp_user_2, "509555555", "Delta Industries")
    from users.models import CompanyCourse
    CompanyCourse.objects.create(company=company_1, course=course, is_active=True)
    CompanyCourse.objects.create(company=company_2, course=course, is_active=True)

    client = APIClient()
    client.force_authenticate(super_director)
    response = client.get("/api/companies/", {"search": "Omega", "page_size": 1})

    assert response.status_code == status.HTTP_200_OK
    assert response.data["count"] == 1
    assert len(response.data["results"]) == 1
    assert response.data["results"][0]["legal_name"] == "Omega Consulting"


@pytest.mark.django_db
def test_super_director_companies_include_pending_company_without_annual_scope():
    super_director = _mk_user("sup4", "sup4@escola.example", "super_director")
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Informática", code="INF")
    _link_super_director_to_courses(super_director, school_year, course)

    company_user = _mk_user("pending_comp", "pending_comp@example.com", "company")
    CompanyProfile.objects.create(
        user=company_user,
        nif="509666666",
        legal_name="Empresa Pendente",
        company_email="pending_comp@example.com",
        contact_name="Contacto",
        contact_email="contacto@empresa.pt",
        status=CompanyProfile.STATUS_PENDING,
        requested_course_ids=[course.id],
    )

    client = APIClient()
    client.force_authenticate(super_director)
    response = client.get("/api/companies/", {"school_year": school_year.code})

    assert response.status_code == status.HTTP_200_OK
    assert {row["legal_name"] for row in response.data["results"]} == {"Empresa Pendente"}


@pytest.mark.django_db
def test_director_companies_include_pending_requested_company_without_annual_scope():
    director = _mk_user("dir_company", "dir_company@escola.example", "director")
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course_inf = Course.objects.create(name="Informática", code="INF")
    course_mkt = Course.objects.create(name="Marketing", code="MKT")
    _link_director_to_courses(director, school_year, course_inf)

    company_user_match = _mk_user("pending_match", "pending_match@example.com", "company")
    CompanyProfile.objects.create(
        user=company_user_match,
        nif="509777777",
        legal_name="Empresa Relevante",
        company_email="pending_match@example.com",
        contact_name="Contacto",
        contact_email="contacto@empresa.pt",
        status=CompanyProfile.STATUS_PENDING,
        requested_course_ids=[course_inf.id],
    )

    company_user_other = _mk_user("pending_other", "pending_other@example.com", "company")
    CompanyProfile.objects.create(
        user=company_user_other,
        nif="509888888",
        legal_name="Empresa Fora do Âmbito",
        company_email="pending_other@example.com",
        contact_name="Contacto",
        contact_email="contacto2@empresa.pt",
        status=CompanyProfile.STATUS_PENDING,
        requested_course_ids=[course_mkt.id],
    )

    client = APIClient()
    client.force_authenticate(director)
    response = client.get("/api/companies/", {"school_year": school_year.code})

    assert response.status_code == status.HTTP_200_OK
    assert {row["legal_name"] for row in response.data["results"]} == {"Empresa Relevante"}


@pytest.mark.django_db
def test_director_companies_include_pending_company_without_preferences_so_it_can_be_reviewed():
    director = _mk_user("dir_review", "dir_review@escola.example", "director")
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course_inf = Course.objects.create(name="Informática", code="INF")
    _link_director_to_courses(director, school_year, course_inf)

    company_user = _mk_user("pending_noprefs", "pending_noprefs@example.com", "company")
    CompanyProfile.objects.create(
        user=company_user,
        nif="509999999",
        legal_name="Empresa Sem Preferências",
        company_email="pending_noprefs@example.com",
        contact_name="Contacto",
        contact_email="contacto@empresa.pt",
        status=CompanyProfile.STATUS_PENDING,
        requested_course_ids=[],
    )

    client = APIClient()
    client.force_authenticate(director)
    response = client.get("/api/companies/", {"school_year": school_year.code})

    assert response.status_code == status.HTTP_200_OK
    assert {row["legal_name"] for row in response.data["results"]} == {"Empresa Sem Preferências"}


@pytest.mark.django_db
def test_super_director_can_filter_companies_ready_for_validation():
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    super_director = _mk_user("sup_ready", "sup_ready@escola.example", "super_director")
    course = Course.objects.create(name="Programação", code="PRG")
    _link_super_director_to_courses(super_director, school_year, course)

    ready_user = _mk_user("company_ready", "company_ready@example.com", "company")
    incomplete_user = _mk_user("company_incomplete", "company_incomplete@example.com", "company")

    ready_profile = CompanyProfile.objects.create(
        user=ready_user,
        nif="508111111",
        legal_name="Empresa Ready",
        company_email="company_ready@example.com",
        contact_name="Contacto",
        contact_email="contacto.ready@empresa.pt",
        phone="210000000",
        status=CompanyProfile.STATUS_PENDING,
    )
    incomplete_profile = CompanyProfile.objects.create(
        user=incomplete_user,
        nif="508222222",
        legal_name="Empresa Incompleta",
        company_email="company_incomplete@example.com",
        contact_name="Contacto",
        contact_email="contacto.incomplete@empresa.pt",
        status=CompanyProfile.STATUS_PENDING,
    )

    client = APIClient()
    client.force_authenticate(super_director)

    ready_response = client.get("/api/companies/", {"validation_ready": "true"})
    assert ready_response.status_code == status.HTTP_200_OK
    ready_ids = {row["id"] for row in ready_response.data["results"]}
    assert str(ready_profile.uuid) in ready_ids
    assert str(incomplete_profile.uuid) not in ready_ids

    incomplete_response = client.get("/api/companies/", {"validation_ready": "false"})
    assert incomplete_response.status_code == status.HTTP_200_OK
    incomplete_ids = {row["id"] for row in incomplete_response.data["results"]}
    assert str(incomplete_profile.uuid) in incomplete_ids
    assert str(ready_profile.uuid) not in incomplete_ids
