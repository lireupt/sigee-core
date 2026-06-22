from datetime import date

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from users.models import (
    CompanyCourse,
    CompanyCourseScope,
    CompanyProfile,
    CompanySchoolYearActivation,
    Course,
    DirectorCourse,
    DirectorProfile,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
    User,
)


def _mk_active_school_year(code="2025/2026"):
    return SchoolYear.objects.create(
        code=code,
        starts_on=date(int(code[:4]), 9, 1),
        ends_on=date(int(code[:4]) + 1, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )


def _mk_company(slug, *, activation_status=CompanyProfile.ACTIVATION_ACTIVE):
    user = User.objects.create_user(
        username=f"company_{slug}",
        email=f"{slug}@company.com",
        role="company",
        password="pass",
    )
    return CompanyProfile.objects.create(
        user=user,
        nif=f"{930000000 + len(slug):09d}",
        legal_name=f"Empresa {slug}",
        company_email=f"{slug}@company.com",
        contact_name="Contacto",
        contact_email=f"contacto_{slug}@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=activation_status,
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


@pytest.mark.django_db
def test_company_detail_exposes_explicit_annual_activation_signal():
    school_year = _mk_active_school_year()
    course = Course.objects.create(name="TIS", code="TIS")
    admin = User.objects.create_user(
        username="super_company_signal",
        email="super_company_signal@example.com",
        password="pass",
        role="super_director",
    )
    _link_super_director_to_courses(admin, school_year, course)
    inactive_company = _mk_company("inactive-global-active")
    active_company = _mk_company("active-global-onboarding", activation_status=CompanyProfile.ACTIVATION_ONBOARDING)
    CompanyCourse.objects.create(company=inactive_company, course=course, is_active=True)
    CompanyCourse.objects.create(company=active_company, course=course, is_active=True)
    CompanyCourseScope.objects.create(company=inactive_company, course=course, school_year=school_year, is_active=True)
    CompanyCourseScope.objects.create(company=active_company, course=course, school_year=school_year, is_active=True)
    activated_at = timezone.now()
    CompanySchoolYearActivation.objects.create(
        company=active_company,
        school_year=school_year,
        is_active=True,
        activated_at=activated_at,
    )

    client = APIClient()
    client.force_authenticate(user=admin)

    inactive_resp = client.get(f"/api/companies/{inactive_company.uuid}/")
    assert inactive_resp.status_code == status.HTTP_200_OK
    assert inactive_resp.data["activation_status"] == CompanyProfile.ACTIVATION_ACTIVE
    assert inactive_resp.data["active_in_active_school_year"] is False
    assert inactive_resp.data["active_school_year_code"] == school_year.code
    assert inactive_resp.data["active_in_active_school_year_activated_at"] is None

    active_resp = client.get(f"/api/companies/{active_company.uuid}/")
    assert active_resp.status_code == status.HTTP_200_OK
    assert active_resp.data["activation_status"] == CompanyProfile.ACTIVATION_ONBOARDING
    assert active_resp.data["active_in_active_school_year"] is True
    assert active_resp.data["active_school_year_code"] == school_year.code
    assert active_resp.data["active_in_active_school_year_activated_at"] is not None


@pytest.mark.django_db
def test_company_list_can_filter_by_explicit_annual_activation_signal():
    school_year = _mk_active_school_year()
    course = Course.objects.create(name="TUR", code="TUR")
    admin = User.objects.create_user(
        username="super_company_list_signal",
        email="super_company_list_signal@example.com",
        password="pass",
        role="super_director",
    )
    _link_super_director_to_courses(admin, school_year, course)
    active_company = _mk_company("listed-active")
    inactive_company = _mk_company("listed-inactive")
    CompanyCourse.objects.create(company=active_company, course=course, is_active=True)
    CompanyCourse.objects.create(company=inactive_company, course=course, is_active=True)
    CompanyCourseScope.objects.create(company=active_company, course=course, school_year=school_year, is_active=True)
    CompanyCourseScope.objects.create(company=inactive_company, course=course, school_year=school_year, is_active=True)
    CompanySchoolYearActivation.objects.create(company=active_company, school_year=school_year, is_active=True)

    client = APIClient()
    client.force_authenticate(user=admin)

    active_resp = client.get("/api/companies/", {"active_in_active_school_year": "true"})
    assert active_resp.status_code == status.HTTP_200_OK
    active_ids = {row["id"] for row in active_resp.data["results"]}
    assert str(active_company.uuid) in active_ids
    assert str(inactive_company.uuid) not in active_ids
    assert all(row["active_in_active_school_year"] is True for row in active_resp.data["results"])

    inactive_resp = client.get("/api/companies/", {"active_in_active_school_year": "false"})
    assert inactive_resp.status_code == status.HTTP_200_OK
    inactive_ids = {row["id"] for row in inactive_resp.data["results"]}
    assert str(inactive_company.uuid) in inactive_ids
    assert str(active_company.uuid) not in inactive_ids
    assert all(row["active_in_active_school_year"] is False for row in inactive_resp.data["results"])


@pytest.mark.django_db
def test_company_me_status_exposes_explicit_annual_activation_signal():
    school_year = _mk_active_school_year()
    course = Course.objects.create(name="INF", code="INF")
    company = _mk_company("me-status", activation_status=CompanyProfile.ACTIVATION_ONBOARDING)
    company.phone = "210000000"
    company.save(update_fields=["phone"])
    CompanyCourse.objects.create(company=company, course=course, is_active=True)
    CompanyCourseScope.objects.create(company=company, course=course, school_year=school_year, is_active=True)
    CompanySchoolYearActivation.objects.create(
        company=company,
        school_year=school_year,
        is_active=True,
        activated_at=timezone.now(),
    )

    client = APIClient()
    client.force_authenticate(user=company.user)

    response = client.get("/api/companies/me/status/")

    assert response.status_code == status.HTTP_200_OK
    assert response.data["activation_status"] == CompanyProfile.ACTIVATION_ONBOARDING
    assert response.data["active_in_active_school_year"] is True
    assert response.data["active_school_year_code"] == school_year.code
    assert response.data["can_submit_offers"] is True


@pytest.mark.django_db
def test_only_super_director_can_activate_company_in_active_school_year():
    school_year = _mk_active_school_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = User.objects.create_user(
        username="dir_activation_guard",
        email="dir_activation_guard@example.com",
        password="pass",
        role="director",
    )
    director_profile = DirectorProfile.objects.create(user=director)
    DirectorCourse.objects.create(director=director_profile, course=course, school_year=school_year, is_active=True)
    company = _mk_company("activation-guard")
    CompanyCourse.objects.create(company=company, course=course, is_active=True)

    client = APIClient()
    client.force_authenticate(user=director)

    response = client.post(f"/api/companies/{company.uuid}/activate-active-school-year/")

    assert response.status_code == status.HTTP_403_FORBIDDEN
