from datetime import date

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from users.models import CompanyCourseScope, CompanyProfile, CompanySchoolYearActivation, Course, SchoolYear, User


def _mk_active_school_year(code="2025/2026"):
    return SchoolYear.objects.create(
        code=code,
        starts_on=date(int(code[:4]), 9, 1),
        ends_on=date(int(code[:4]) + 1, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )


def _mk_company(slug="operational"):
    user = User.objects.create_user(
        username=f"company_{slug}",
        email=f"{slug}@company.com",
        role="company",
        password="pass",
    )
    profile = CompanyProfile.objects.create(
        user=user,
        nif=f"{910000000 + len(slug):09d}",
        legal_name=f"Empresa {slug}",
        company_email=f"{slug}@company.com",
        contact_name="Contacto",
        contact_email="contacto@example.com",
        phone="210000000",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    return user, profile


def _payload(course_id):
    return {
        "course": course_id,
        "title": "Estágio anual",
        "description": "Descrição",
        "slots": 1,
        "location": "Cidade Exemplo",
        "suggested_weekdays": ["mon", "tue", "wed"],
        "suggested_time_start": "09:00",
        "suggested_time_end": "17:00",
        "suggested_break_minutes": 60,
    }


def _response_detail(response):
    """Walk the response payload looking for a non-dict ``detail`` string.

    The error envelope has evolved from a flat ``{"detail": "..."}`` shape to
    nested forms that surface field-level context next to the message, so we
    recurse until we hit a leaf to keep assertions tolerant of those edits.
    """

    def _walk(value):
        if value is None:
            return None
        if isinstance(value, str):
            return str(value)
        if hasattr(value, "items"):
            nested = value.get("detail") if value.get("detail") is not value else None
            if nested is not None:
                resolved = _walk(nested)
                if resolved is not None:
                    return resolved
            error = value.get("error")
            if error is not None and error is not value:
                resolved = _walk(error)
                if resolved is not None:
                    return resolved
        return None

    resolved = _walk(response.data)
    if resolved is None:
        return str(response.data)
    return resolved


@pytest.mark.django_db
def test_company_can_create_internship_when_active_in_active_school_year():
    school_year = _mk_active_school_year()
    course = Course.objects.create(name="TIS", code="TIS")
    company_user, company = _mk_company("active-create")
    CompanyCourseScope.objects.create(company=company, course=course, school_year=school_year, is_active=True)
    CompanySchoolYearActivation.objects.create(company=company, school_year=school_year, is_active=True)

    client = APIClient()
    client.force_authenticate(user=company_user)
    response = client.post("/api/internships/", _payload(course.id), format="json")

    assert response.status_code == status.HTTP_201_CREATED


@pytest.mark.django_db
def test_company_cannot_create_internship_when_only_legacy_global_activation_exists():
    school_year = _mk_active_school_year()
    course = Course.objects.create(name="ENG", code="ENG")
    company_user, company = _mk_company("global-only")
    CompanyCourseScope.objects.create(company=company, course=course, school_year=school_year, is_active=True)

    client = APIClient()
    client.force_authenticate(user=company_user)
    response = client.post("/api/internships/", _payload(course.id), format="json")

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert "A empresa não está ativa no ano letivo ativo." in _response_detail(response)


@pytest.mark.django_db
def test_company_cannot_create_internship_when_no_active_school_year_exists():
    course = Course.objects.create(name="MM", code="MM")
    company_user, _company = _mk_company("no-active-year")

    client = APIClient()
    client.force_authenticate(user=company_user)
    response = client.post("/api/internships/", _payload(course.id), format="json")

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert "Não existe um ano letivo ativo" in _response_detail(response)


@pytest.mark.django_db
def test_company_status_can_submit_offers_uses_annual_activation():
    school_year = _mk_active_school_year()
    course = Course.objects.create(name="TUR", code="TUR")
    company_user, company = _mk_company("status-annual")
    CompanyCourseScope.objects.create(company=company, course=course, school_year=school_year, is_active=True)

    client = APIClient()
    client.force_authenticate(user=company_user)

    before = client.get("/api/companies/me/status/")
    assert before.status_code == status.HTTP_200_OK
    assert before.data["can_submit_offers"] is False

    CompanySchoolYearActivation.objects.create(company=company, school_year=school_year, is_active=True)

    after = client.get("/api/companies/me/status/")
    assert after.status_code == status.HTTP_200_OK
    assert after.data["can_submit_offers"] is True


@pytest.mark.django_db
def test_company_status_requires_active_course_scope_to_submit_offers():
    school_year = _mk_active_school_year()
    _course = Course.objects.create(name="TUR2", code="TUR2")
    company_user, company = _mk_company("status-no-scope")
    CompanySchoolYearActivation.objects.create(company=company, school_year=school_year, is_active=True)

    client = APIClient()
    client.force_authenticate(user=company_user)

    response = client.get("/api/companies/me/status/")

    assert response.status_code == status.HTTP_200_OK
    assert response.data["authorized_course_count"] == 0
    assert response.data["has_authorized_courses_in_active_school_year"] is False
    assert response.data["can_submit_offers"] is False


@pytest.mark.django_db
def test_company_status_requires_approved_account_to_submit_offers():
    school_year = _mk_active_school_year()
    course = Course.objects.create(name="INF", code="INF")
    company_user = User.objects.create_user(
        username="company_pending_scope",
        email="company_pending_scope@example.com",
        role="company",
        password="pass",
    )
    company = CompanyProfile.objects.create(
        user=company_user,
        nif="919999999",
        legal_name="Empresa Pending",
        company_email="company_pending_scope@example.com",
        contact_name="Contacto",
        contact_email="contacto.pending@example.com",
        phone="210000000",
        status=CompanyProfile.STATUS_PENDING,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    CompanyCourseScope.objects.create(company=company, course=course, school_year=school_year, is_active=True)
    CompanySchoolYearActivation.objects.create(company=company, school_year=school_year, is_active=True)

    client = APIClient()
    client.force_authenticate(user=company_user)

    response = client.get("/api/companies/me/status/")

    assert response.status_code == status.HTTP_200_OK
    assert response.data["authorized_course_count"] == 1
    assert response.data["can_submit_offers"] is False


@pytest.mark.django_db
def test_company_cannot_create_internship_after_super_director_deactivates_active_year():
    school_year = _mk_active_school_year()
    course = Course.objects.create(name="ATV", code="ATV")
    admin = User.objects.create_user(
        username="super_deactivate_guardrail",
        email="super_deactivate_guardrail@escola.example",
        role="super_director",
        password="pass",
    )
    company_user, company = _mk_company("deactivated-create")
    CompanyCourseScope.objects.create(company=company, course=course, school_year=school_year, is_active=True)
    CompanySchoolYearActivation.objects.create(company=company, school_year=school_year, is_active=True)

    admin_client = APIClient()
    admin_client.force_authenticate(user=admin)
    deactivate = admin_client.post(f"/api/companies/{company.uuid}/deactivate-active-school-year/")
    assert deactivate.status_code == status.HTTP_200_OK

    client = APIClient()
    client.force_authenticate(user=company_user)
    response = client.post("/api/internships/", _payload(course.id), format="json")

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert "A empresa não está ativa no ano letivo ativo." in _response_detail(response)
