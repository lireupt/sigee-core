import pytest
from rest_framework import status
from rest_framework.test import APIClient

from tests.helpers.director_scope import assign_director_to_course
from users.models import (
    User,
    CompanyProfile,
    DirectorProfile,
    Course,
    CompanyCourse,
    CompanyCourseScope,
    CompanySchoolYearActivation,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
)


def create_course(name, code):
    return Course.objects.create(name=name, code=code)


def create_company(email, courses):
    user = User.objects.create_user(username=email.split("@")[0], email=email, role="company", password="pass")
    profile = CompanyProfile.objects.create(
        user=user,
        nif=str(100000000 + user.id).zfill(9),
        legal_name="ACME",
        company_email=email,
        contact_name="Contact",
        contact_email="contact@example.com",
        status=CompanyProfile.STATUS_APPROVED,
    )
    for course in courses:
        CompanyCourse.objects.create(company=profile, course=course, is_active=True)
    active_year = SchoolYear.objects.filter(status=SchoolYear.STATUS_ACTIVE).first()
    if active_year:
        CompanySchoolYearActivation.objects.get_or_create(
            company=profile,
            school_year=active_year,
            defaults={"is_active": True},
        )
    return user


def create_director(email, courses):
    user = User.objects.create_user(username=email.split("@")[0], email=email, role="director", password="pass")
    DirectorProfile.objects.create(user=user)
    years = list(SchoolYear.objects.all()) or [None]
    for course in courses:
        for school_year in years:
            assign_director_to_course(
                user,
                course,
                school_year=school_year,
                curricular_year=2,
                class_group_code=f"2A-{course.code}-{getattr(school_year, 'code', 'default')}",
                group_name=f"Grupo {email}",
            )
    return user


def add_company_course_scope(company, course, school_year, *, is_active=True):
    return CompanyCourseScope.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        is_active=is_active,
    )


def internship_payload(course_id):
    return {
        "course": course_id,
        "title": "Stage",
        "description": "Desc",
        "slots": 1,
        "location": "Porto",
        "suggested_weekdays": ["mon", "tue", "wed"],
        "suggested_time_start": "09:00",
        "suggested_time_end": "17:00",
        "suggested_break_minutes": 60,
    }


@pytest.mark.django_db
def test_director_company_list_scoped_to_courses():
    SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    course_a = create_course("TIS", "TIS")
    course_b = create_course("ENG", "ENG")
    company_a = create_company("a@company.com", [course_a])
    create_company("b@company.com", [course_b])
    director = create_director("dir@escola.example", [course_a])

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.get("/api/companies/", HTTP_HOST="localhost")
    assert resp.status_code == status.HTTP_200_OK
    ids = {item["id"] for item in resp.data["results"]}
    assert ids == {str(company_a.company_profile.uuid)}


@pytest.mark.django_db
def test_multi_course_company_visible_to_multiple_directors():
    SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    course_a = create_course("TIS", "TIS")
    course_b = create_course("ENG", "ENG")
    company = create_company("multi@company.com", [course_a, course_b])
    director_a = create_director("dir_a@escola.example", [course_a])
    director_b = create_director("dir_b@escola.example", [course_b])

    client = APIClient()
    client.force_authenticate(user=director_a)
    resp_a = client.get("/api/companies/", HTTP_HOST="localhost")
    assert resp_a.status_code == status.HTTP_200_OK
    ids_a = {item["id"] for item in resp_a.data["results"]}
    assert str(company.company_profile.uuid) in ids_a

    client.force_authenticate(user=director_b)
    resp_b = client.get("/api/companies/", HTTP_HOST="localhost")
    assert resp_b.status_code == status.HTTP_200_OK
    ids_b = {item["id"] for item in resp_b.data["results"]}
    assert str(company.company_profile.uuid) in ids_b


@pytest.mark.django_db
def test_super_director_company_list_returns_course_companies_across_school_years():
    school_year_a = SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    school_year_b = SchoolYear.objects.create(
        code="2026/2027",
        starts_on="2026-09-01",
        ends_on="2027-08-31",
        status=SchoolYear.STATUS_PLANNED,
    )
    course = create_course("TIS Scope", "TISS")
    company = create_company("scope@company.com", [course])
    super_director = User.objects.create_user(
        username="sup_scope_year",
        email="sup_scope_year@escola.example",
        role="super_director",
        password="pass",
    )
    group = OperationalGroup.objects.create(name="Coordenação TIS", is_active=True)
    OperationalGroupMembership.objects.create(
        group=group,
        user=super_director,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    OperationalGroupCourse.objects.create(group=group, course=course)

    client = APIClient()
    client.force_authenticate(user=super_director)

    # Coordination areas are permanent: a super-director keeps access to every
    # company linked to their course regardless of the requested school year.
    # Annual narrowing of operational data (turmas, enrollments) happens
    # downstream, not at the company-list endpoint.
    resp_a = client.get("/api/companies/", {"school_year": school_year_a.code}, HTTP_HOST="localhost")
    assert resp_a.status_code == status.HTTP_200_OK
    assert {item["id"] for item in resp_a.data["results"]} == {str(company.company_profile.uuid)}

    resp_b = client.get("/api/companies/", {"school_year": school_year_b.code}, HTTP_HOST="localhost")
    assert resp_b.status_code == status.HTTP_200_OK
    assert {item["id"] for item in resp_b.data["results"]} == {str(company.company_profile.uuid)}


@pytest.mark.django_db
def test_director_company_list_prefers_year_aware_scope_for_requested_school_year():
    school_year_a = SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    school_year_b = SchoolYear.objects.create(
        code="2026/2027",
        starts_on="2026-09-01",
        ends_on="2027-08-31",
        status=SchoolYear.STATUS_PLANNED,
    )
    course = create_course("TIS Scope", "TSCP")
    company = create_company("scoped@company.com", [course]).company_profile
    director = create_director("scoped_dir@escola.example", [course])

    add_company_course_scope(company, course, school_year_a, is_active=True)
    add_company_course_scope(company, course, school_year_b, is_active=False)

    client = APIClient()
    client.force_authenticate(user=director)

    resp_a = client.get("/api/companies/", {"school_year": school_year_a.code}, HTTP_HOST="localhost")
    assert resp_a.status_code == status.HTTP_200_OK
    assert {item["id"] for item in resp_a.data["results"]} == {str(company.uuid)}

    resp_b = client.get("/api/companies/", {"school_year": school_year_b.code}, HTTP_HOST="localhost")
    assert resp_b.status_code == status.HTTP_200_OK
    assert resp_b.data["count"] == 0


@pytest.mark.django_db
def test_director_company_list_falls_back_to_legacy_company_course_when_year_scope_missing():
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = create_course("ENG Scope", "ENSC")
    company = create_company("legacy-scope@company.com", [course]).company_profile
    director = create_director("legacy_scope_dir@escola.example", [course])

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.get("/api/companies/", {"school_year": school_year.code}, HTTP_HOST="localhost")

    assert resp.status_code == status.HTTP_200_OK
    assert {item["id"] for item in resp.data["results"]} == {str(company.uuid)}


@pytest.mark.django_db
def test_company_cannot_create_internship_for_unlinked_course():
    course_a = create_course("TIS", "TIS")
    course_b = create_course("ENG", "ENG")
    company = create_company("comp@company.com", [course_a])

    client = APIClient()
    client.force_authenticate(user=company)
    resp = client.post("/api/internships/", internship_payload(course_b.id), format="json")
    assert resp.status_code in {status.HTTP_400_BAD_REQUEST, status.HTTP_403_FORBIDDEN}
    fields = resp.data.get("error", {}).get("fields", {}) if isinstance(resp.data, dict) else {}
    if resp.status_code == status.HTTP_400_BAD_REQUEST:
        assert "course" in fields


@pytest.mark.django_db
def test_director_internship_list_scoped_to_courses():
    SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    course_a = create_course("TIS", "TIS")
    course_b = create_course("ENG", "ENG")
    company = create_company("comp@company.com", [course_a, course_b])
    director = create_director("dir@escola.example", [course_a])

    client = APIClient()
    client.force_authenticate(user=company)
    internship_a = client.post("/api/internships/", internship_payload(course_a.id), format="json").data
    internship_b = client.post("/api/internships/", internship_payload(course_b.id), format="json").data

    client.force_authenticate(user=director)
    resp = client.get("/api/internships/")
    assert resp.status_code == status.HTTP_200_OK
    ids = {item["id"] for item in resp.data["results"]}
    assert ids == {internship_a["id"]}
    assert internship_b["id"] not in ids
