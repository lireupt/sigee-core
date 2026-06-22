from datetime import date, datetime, timedelta

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient, APIRequestFactory, force_authenticate

from internships.models import Internship, InternshipOffer
from internships.views import InternshipOfferViewSet
from tests.helpers.director_scope import assign_director_to_course
from users.models import CompanyCourse, CompanyCourseScope, CompanyProfile, CompanySchoolYearActivation, Course, DirectorProfile, SchoolYear, User


def _mk_school_year(code, start, end, status_value):
    return SchoolYear.objects.create(code=code, starts_on=start, ends_on=end, status=status_value)


def _mk_company(course, slug="base"):
    user = User.objects.create_user(
        username=f"company_{slug}",
        email=f"{slug}@company.com",
        role="company",
        password="pass",
    )
    company = CompanyProfile.objects.create(
        user=user,
        nif=f"{500000000 + len(slug):09d}",
        legal_name=f"Empresa {slug}",
        company_email=f"{slug}@company.com",
        contact_name="Contacto",
        contact_email="contacto@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    CompanyCourse.objects.create(company=company, course=course, is_active=True)
    active_year = SchoolYear.objects.filter(status=SchoolYear.STATUS_ACTIVE).first()
    if active_year:
        CompanySchoolYearActivation.objects.get_or_create(
            company=company,
            school_year=active_year,
            defaults={"is_active": True},
        )
    return user, company


def _mk_company_scope(company, course, school_year, *, is_active=True):
    return CompanyCourseScope.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        is_active=is_active,
    )


def _mk_director(course, *school_years, slug="base"):
    user = User.objects.create_user(
        username=f"director_{slug}",
        email=f"director_{slug}@escola.example",
        role="director",
        password="pass",
    )
    DirectorProfile.objects.create(user=user)
    years = school_years or (SchoolYear.objects.filter(status=SchoolYear.STATUS_ACTIVE).order_by("-starts_on").first(),)
    for school_year in years:
        if school_year is None:
            continue
        assign_director_to_course(
            user,
            course,
            school_year=school_year,
            curricular_year=3,
            class_group_code=f"3A-{course.code}-{school_year.code}",
            group_name=f"Grupo {slug}",
        )
    return user


def _mk_internship(company, course, *, school_year=None, title="Estagio", status_value=Internship.STATUS_APPROVED):
    return Internship.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        title=title,
        description="Descricao",
        slots=1,
        location="Cidade Exemplo",
        status=status_value,
        start_date=timezone.localdate(),
        end_date=timezone.localdate() + timedelta(days=30),
    )


def _mk_offer(company, course, *, school_year=None, title="Oferta", status_value=InternshipOffer.STATUS_PUBLISHED):
    return InternshipOffer.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        title=title,
        description="Descricao",
        location="Cidade Exemplo",
        vacancies=1,
        area="Informatica",
        requirements="",
        start_date=timezone.localdate(),
        end_date=timezone.localdate() + timedelta(days=30),
        status=status_value,
    )


def _rows(payload):
    if isinstance(payload, dict):
        return payload.get("results", [])
    return payload


@pytest.mark.django_db
def test_internship_list_prefers_explicit_school_year_and_keeps_legacy_null_rows():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    previous = _mk_school_year("2024/2025", date(2024, 9, 1), date(2025, 8, 31), SchoolYear.STATUS_CLOSED)
    course = Course.objects.create(name="TIS", code="TIS")
    _, company = _mk_company(course, "yearscope")
    director = _mk_director(course, active, previous, slug="yearscope")

    explicit_active = _mk_internship(company, course, school_year=active, title="Atual")
    explicit_previous = _mk_internship(company, course, school_year=previous, title="Anterior")
    legacy_active = _mk_internship(company, course, school_year=None, title="Legado")
    explicit_previous_conflict = _mk_internship(company, course, school_year=previous, title="Anterior explicito")

    Internship.objects.filter(pk=legacy_active.pk).update(
        created_at=timezone.make_aware(datetime(2025, 10, 15, 10, 0))
    )
    Internship.objects.filter(pk=explicit_previous.pk).update(
        created_at=timezone.make_aware(datetime(2025, 10, 10, 10, 0))
    )
    Internship.objects.filter(pk=explicit_previous_conflict.pk).update(
        created_at=timezone.make_aware(datetime(2025, 10, 20, 10, 0))
    )

    client = APIClient()
    client.force_authenticate(user=director)

    active_resp = client.get("/api/internships/")
    assert active_resp.status_code == status.HTTP_200_OK
    active_ids = {item["id"] for item in _rows(active_resp.data)}
    assert active_ids == {str(explicit_active.id), str(legacy_active.id)}

    previous_resp = client.get("/api/internships/", {"school_year": previous.code})
    assert previous_resp.status_code == status.HTTP_200_OK
    previous_ids = {item["id"] for item in _rows(previous_resp.data)}
    assert previous_ids == {str(explicit_previous.id), str(explicit_previous_conflict.id)}


@pytest.mark.django_db
def test_internship_detail_requires_matching_school_year_context():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    previous = _mk_school_year("2024/2025", date(2024, 9, 1), date(2025, 8, 31), SchoolYear.STATUS_CLOSED)
    course = Course.objects.create(name="ELE", code="ELE")
    _, company = _mk_company(course, "internshipdetail")
    director = _mk_director(course, active, previous, slug="internshipdetail")
    active_internship = _mk_internship(company, course, school_year=active, title="Estágio ativo")
    previous_internship = _mk_internship(company, course, school_year=previous, title="Estágio anterior")

    client = APIClient()
    client.force_authenticate(user=director)

    blocked = client.get(f"/api/internships/{previous_internship.id}/")
    assert blocked.status_code == status.HTTP_404_NOT_FOUND

    allowed_previous = client.get(f"/api/internships/{previous_internship.id}/", {"school_year": previous.code})
    assert allowed_previous.status_code == status.HTTP_200_OK
    assert str(allowed_previous.data["id"]) == str(previous_internship.id)

    allowed_active = client.get(f"/api/internships/{active_internship.id}/")
    assert allowed_active.status_code == status.HTTP_200_OK
    assert str(allowed_active.data["id"]) == str(active_internship.id)


@pytest.mark.django_db
def test_company_created_internship_sets_explicit_school_year_from_context():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="ENG", code="ENG")
    company_user, company = _mk_company(course, "createyear")

    client = APIClient()
    client.force_authenticate(user=company_user)
    response = client.post(
        "/api/internships/",
        {
            "course": course.id,
            "title": "Novo estagio",
            "description": "Descricao",
            "location": "Cidade Exemplo",
            "suggested_weekdays": ["mon", "wed"],
            "suggested_time_start": "09:00",
            "suggested_time_end": "17:00",
            "suggested_break_minutes": 60,
            "slots": 1,
        },
        format="json",
    )

    assert response.status_code == status.HTTP_201_CREATED
    internship = Internship.objects.get(pk=response.data["id"])
    assert internship.company_id == company.id
    assert internship.school_year_id == active.id
    assert response.data["school_year"] == active.id
    assert response.data["school_year_code"] == active.code


@pytest.mark.django_db
def test_company_can_create_internship_when_year_aware_scope_exists():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="MM", code="MM")
    company_user, company = _mk_company(course, "scopeok")
    CompanyCourse.objects.filter(company=company, course=course).delete()
    _mk_company_scope(company, course, active, is_active=True)

    client = APIClient()
    client.force_authenticate(user=company_user)
    response = client.post(
        "/api/internships/",
        {
            "course": course.id,
            "title": "Estagio com scope",
            "description": "Descricao",
            "location": "Cidade Exemplo",
            "suggested_weekdays": ["mon", "wed"],
            "suggested_time_start": "09:00",
            "suggested_time_end": "17:00",
            "suggested_break_minutes": 60,
            "slots": 1,
        },
        format="json",
    )

    assert response.status_code == status.HTTP_201_CREATED


@pytest.mark.django_db
def test_company_cannot_create_internship_when_year_aware_scope_for_year_is_inactive():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="DES", code="DES")
    company_user, company = _mk_company(course, "scopeblocked")
    _mk_company_scope(company, course, active, is_active=False)

    client = APIClient()
    client.force_authenticate(user=company_user)
    response = client.post(
        "/api/internships/",
        {
            "course": course.id,
            "title": "Estagio bloqueado",
            "description": "Descricao",
            "location": "Cidade Exemplo",
            "suggested_weekdays": ["mon", "wed"],
            "suggested_time_start": "09:00",
            "suggested_time_end": "17:00",
            "suggested_break_minutes": 60,
            "slots": 1,
        },
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "course" in response.data.get("error", {}).get("fields", {})


@pytest.mark.django_db
def test_company_can_operate_for_one_course_and_is_blocked_for_another_in_same_year():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    inf = Course.objects.create(name="Informática", code="INF")
    ani = Course.objects.create(name="Animação", code="ANI")
    company_user, company = _mk_company(inf, "course-split")
    CompanyCourse.objects.create(company=company, course=ani, is_active=True)
    CompanyCourseScope.objects.filter(company=company, course=inf).delete()
    _mk_company_scope(company, inf, active, is_active=True)
    _mk_company_scope(company, ani, active, is_active=False)

    client = APIClient()
    client.force_authenticate(user=company_user)

    allowed = client.post(
        "/api/internships/",
        {
            "course": inf.id,
            "title": "Estagio informatica",
            "description": "Descricao",
            "location": "Cidade Exemplo",
            "suggested_weekdays": ["mon", "wed"],
            "suggested_time_start": "09:00",
            "suggested_time_end": "17:00",
            "suggested_break_minutes": 60,
            "slots": 1,
        },
        format="json",
    )
    blocked = client.post(
        "/api/internships/",
        {
            "course": ani.id,
            "title": "Estagio animacao",
            "description": "Descricao",
            "location": "Cidade Exemplo",
            "suggested_weekdays": ["mon", "wed"],
            "suggested_time_start": "09:00",
            "suggested_time_end": "17:00",
            "suggested_break_minutes": 60,
            "slots": 1,
        },
        format="json",
    )

    assert allowed.status_code == status.HTTP_201_CREATED
    assert blocked.status_code == status.HTTP_400_BAD_REQUEST
    assert "course" in blocked.data.get("error", {}).get("fields", {})


@pytest.mark.django_db
def test_company_can_create_internship_via_legacy_fallback_when_year_scope_missing():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    course = Course.objects.create(name="TUR", code="TUR")
    company_user, _company = _mk_company(course, "legacyfallback")

    client = APIClient()
    client.force_authenticate(user=company_user)
    response = client.post(
        "/api/internships/",
        {
            "course": course.id,
            "title": "Estagio legado",
            "description": "Descricao",
            "location": "Cidade Exemplo",
            "suggested_weekdays": ["mon", "wed"],
            "suggested_time_start": "09:00",
            "suggested_time_end": "17:00",
            "suggested_break_minutes": 60,
            "slots": 1,
        },
        format="json",
    )

    assert response.status_code == status.HTTP_201_CREATED


@pytest.mark.django_db
def test_internship_offer_viewset_list_prefers_explicit_school_year_over_created_at():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), SchoolYear.STATUS_ACTIVE)
    previous = _mk_school_year("2024/2025", date(2024, 9, 1), date(2025, 8, 31), SchoolYear.STATUS_CLOSED)
    course = Course.objects.create(name="TUR", code="TUR")
    _, company = _mk_company(course, "offerscope")
    director = _mk_director(course, active, previous, slug="offerscope")

    active_offer = _mk_offer(company, course, school_year=active, title="Oferta atual")
    previous_offer = _mk_offer(company, course, school_year=previous, title="Oferta anterior")
    legacy_offer = _mk_offer(company, course, school_year=None, title="Oferta legado")

    InternshipOffer.objects.filter(pk=previous_offer.pk).update(
        created_at=timezone.make_aware(datetime(2025, 10, 5, 9, 0))
    )
    InternshipOffer.objects.filter(pk=legacy_offer.pk).update(
        created_at=timezone.make_aware(datetime(2025, 10, 8, 9, 0))
    )

    factory = APIRequestFactory()
    view = InternshipOfferViewSet.as_view({"get": "list"})

    active_request = factory.get("/api/offers/", {"school_year": active.code})
    force_authenticate(active_request, user=director)
    active_response = view(active_request)
    assert active_response.status_code == status.HTTP_200_OK
    active_ids = {item["id"] for item in _rows(active_response.data)}
    assert active_ids == {str(active_offer.id), str(legacy_offer.id)}

    previous_request = factory.get("/api/offers/", {"school_year": previous.code})
    force_authenticate(previous_request, user=director)
    previous_response = view(previous_request)
    assert previous_response.status_code == status.HTTP_200_OK
    previous_ids = {item["id"] for item in _rows(previous_response.data)}
    assert previous_ids == {str(previous_offer.id)}
