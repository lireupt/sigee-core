from datetime import date

import pytest
from django.core import mail
from rest_framework.test import APIClient

from users.models import (
    ClassGroup,
    CompanyAccessActivationToken,
    CompanyCourse,
    CompanyCourseAssociationRequest,
    CompanyCourseScope,
    CompanyProfile,
    CompanySchoolYearActivation,
    Course,
    CurricularYear,
    DomainEvent,
    Notification,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupCourseDirectorAssignment,
    OperationalGroupMembership,
    SchoolYear,
    User,
)
from internships.models import Internship


def _active_year():
    return SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )


def _director_with_course(course):
    from tests.helpers.director_scope import assign_director_to_course

    director = User.objects.create_user(
        username="director-managed-company",
        email="director-managed-company@escola.example",
        role="director",
        password="pass",
    )
    school_year = SchoolYear.objects.filter(status=SchoolYear.STATUS_ACTIVE).order_by("-starts_on").first()
    assign_director_to_course(
        director,
        course,
        school_year=school_year,
        curricular_year=2,
        class_group_code=f"2A-{course.code}",
        group_name="Direção TIS",
    )
    return director


def _director_with_operational_course(course, school_year, *, username="director-proposal"):
    director = User.objects.create_user(
        username=username,
        email=f"{username}@escola.example",
        role="director",
        password="pass",
    )
    group = OperationalGroup.objects.create(name=f"Direção {course.code} {username}", is_active=True)
    OperationalGroupMembership.objects.create(
        group=group,
        user=director,
        role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
    )
    group_course = OperationalGroupCourse.objects.create(group=group, course=course)
    curricular_year, _ = CurricularYear.objects.get_or_create(
        value=1,
        defaults={"label": "1.º", "ordering": 1, "is_active": True},
    )
    class_group = ClassGroup.objects.create(
        school_year=school_year,
        course=course,
        curricular_year=1,
        code=f"1{course.code}",
    )
    OperationalGroupCourseDirectorAssignment.objects.create(
        group_course=group_course,
        curricular_year=curricular_year,
        class_group=class_group,
        director=director,
        status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
        is_active=True,
    )
    return director


def _company_for_course(course, school_year, *, user=None, nif="509999990", email="empresa@example.com"):
    company = CompanyProfile.objects.create(
        user=user,
        nif=nif,
        legal_name=f"Empresa {course.code}",
        trade_name=f"Empresa {course.code}",
        name=f"Empresa {course.code}",
        company_email=email,
        contact_name="Contacto Empresa",
        contact_email=email,
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
        access_status=CompanyProfile.ACCESS_ACTIVE_WITH_ACCOUNT if user else CompanyProfile.ACCESS_MANAGED_BY_SCHOOL,
    )
    CompanyCourse.objects.create(company=company, course=course, is_active=True)
    CompanyCourseScope.objects.create(company=company, course=course, school_year=school_year, is_active=True)
    CompanySchoolYearActivation.objects.create(company=company, school_year=school_year, is_active=True)
    return company


def _proposal_payload(course, **overrides):
    payload = {
        "course": course.id,
        "title": "Proposta criada pela escola",
        "description": "Descrição da proposta",
        "location": "Cidade Exemplo",
        "slots": 1,
        "required_skills": "Python",
        "suggested_time_start": "09:00",
        "suggested_time_end": "17:00",
        "suggested_break_minutes": 60,
        "suggested_days": [
            {"weekday": "mon", "expected_hours": 7, "is_active": True},
            {"weekday": "tue", "expected_hours": 7, "is_active": True},
            {"weekday": "wed", "expected_hours": 7, "is_active": True},
            {"weekday": "thu", "expected_hours": 7, "is_active": True},
            {"weekday": "fri", "expected_hours": 7, "is_active": True},
        ],
    }
    payload.update(overrides)
    return payload


@pytest.mark.django_db
def test_director_creates_company_in_pending_state_with_association_request():
    school_year = _active_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _director_with_operational_course(course, school_year, username="director-managed-company")

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.post(
        "/api/companies/",
        {
            "legal_name": "Empresa Manual",
            "vat_number": "509999991",
            "company_email": "manual@example.com",
            "phone": "210000000",
            "address_line": "Rua da Escola",
            "contact_name": "Ana Contacto",
            "course_ids": [course.id],
            "school_year": school_year.code,
            "data_origin": {"legal_name": "external_lookup", "address_line": "external_lookup"},
            "lookup_meta": {"provider": "nifpt", "fetched_at": "2026-05-15T10:00:00Z"},
        },
        format="json",
    )

    assert response.status_code == 201, response.data
    company = CompanyProfile.objects.get(nif="509999991")
    assert company.user is None
    assert company.managed_by == director
    # Governance gate: DC criou, fica PENDING sem ativação operacional.
    assert company.status == CompanyProfile.STATUS_PENDING
    assert company.activation_status == CompanyProfile.ACTIVATION_ONBOARDING
    assert company.access_status == CompanyProfile.ACCESS_MANAGED_BY_SCHOOL
    assert company.approved_at is None
    assert company.approved_by is None
    assert company.tipo_validacao == "automatic"
    assert company.data_origin["source"] == "director_manual_create"
    # CompanyCourse "legacy global relation" continua a ser registada como referência
    assert CompanyCourse.objects.filter(company=company, course=course).exists()
    # Sem scope ativo nem ativação anual antes do Super Diretor aprovar.
    assert not CompanyCourseScope.objects.filter(company=company).exists()
    assert not CompanySchoolYearActivation.objects.filter(company=company, is_active=True).exists()
    # Sem email de ativação opcional (esse só é enviado após aprovação real).
    assert not CompanyAccessActivationToken.objects.filter(company=company).exists()
    assert mail.outbox == []
    # Pedido pendente criado e visível para o Super DC.
    assert CompanyCourseAssociationRequest.objects.filter(
        company=company,
        course=course,
        school_year=school_year,
        status=CompanyCourseAssociationRequest.STATUS_PENDING,
        requested_by=director,
    ).exists()


@pytest.mark.django_db
def test_super_director_creates_operational_company_from_same_endpoint():
    school_year = _active_year()
    course = Course.objects.create(name="Informática", code="INF")
    super_director = User.objects.create_user(
        username="super-managed-company",
        email="super-managed-company@escola.example",
        role="super_director",
        password="pass",
    )

    client = APIClient()
    client.force_authenticate(user=super_director)
    response = client.post(
        "/api/companies/",
        {
            "legal_name": "Empresa Super",
            "vat_number": "509999993",
            "company_email": "super-company@example.com",
            "address_line": "Rua da Supervisão",
            "contact_name": "Bruno Contacto",
            "course_ids": [course.id],
            "school_year": school_year.code,
        },
        format="json",
        HTTP_X_ACTING_CONTEXT="super_director",
    )

    assert response.status_code == 201
    company = CompanyProfile.objects.get(nif="509999993")
    assert company.user is None
    assert company.managed_by == super_director
    assert company.access_status == CompanyProfile.ACCESS_ACTIVATION_PENDING
    assert CompanyCourseScope.objects.filter(company=company, course=course, school_year=school_year).exists()
    assert len(mail.outbox) == 1


@pytest.mark.django_db
def test_company_access_activation_creates_single_company_user():
    _active_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _director_with_course(course)
    company = CompanyProfile.objects.create(
        user=None,
        managed_by=director,
        nif="509999992",
        legal_name="Empresa Ativável",
        company_email="activavel@example.com",
        contact_name="Ana",
        contact_email="ana@example.com",
        phone="210000000",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
        access_status=CompanyProfile.ACCESS_ACTIVATION_PENDING,
    )
    raw_token, token = CompanyAccessActivationToken.issue_for_company(company, created_by=director)

    client = APIClient()
    response = client.post(
        f"/api/company-access/activate/{raw_token}/",
        {"password": "strong-pass-123", "password_confirm": "strong-pass-123"},
        format="json",
    )

    assert response.status_code == 201
    company.refresh_from_db()
    token.refresh_from_db()
    assert company.user is not None
    assert company.user.email == "activavel@example.com"
    assert company.access_status == CompanyProfile.ACCESS_ACTIVE_WITH_ACCOUNT
    assert company.access_activated_at is not None
    assert token.used_at is not None

    second = client.post(
        f"/api/company-access/activate/{raw_token}/",
        {"password": "strong-pass-123", "password_confirm": "strong-pass-123"},
        format="json",
    )
    assert second.status_code == 404


@pytest.mark.django_db
def test_director_creates_internship_proposal_on_behalf_of_existing_company():
    school_year = _active_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _director_with_operational_course(course, school_year)
    company = _company_for_course(course, school_year, nif="509999981", email="sem-conta@example.com")

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.post(
        f"/api/companies/{company.uuid}/internship-proposals/",
        _proposal_payload(course),
        format="json",
    )

    assert response.status_code == 201
    internship = Internship.objects.get(id=response.data["id"])
    assert internship.company == company
    assert internship.created_by == director
    assert internship.created_on_behalf_of_company is True
    assert internship.source == Internship.SOURCE_DIRECTOR_CREATED
    assert internship.created_by_context == "director"
    assert len(mail.outbox) == 1
    assert "Nova proposta de estágio" in mail.outbox[0].subject
    assert CompanyAccessActivationToken.objects.filter(company=company, used_at__isnull=True).exists()
    assert DomainEvent.objects.filter(
        event_type="internship_proposal_created_on_behalf_of_company",
        entity_id=str(internship.id),
    ).exists()


@pytest.mark.django_db
def test_nested_proposal_endpoint_ignores_company_id_from_body():
    school_year = _active_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _director_with_operational_course(course, school_year, username="director-ignore-company")
    target_company = _company_for_course(course, school_year, nif="509999982", email="target@example.com")
    other_company = _company_for_course(course, school_year, nif="509999983", email="other@example.com")

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.post(
        f"/api/companies/{target_company.uuid}/internship-proposals/",
        _proposal_payload(course, company=other_company.uuid, company_id=other_company.id),
        format="json",
    )

    assert response.status_code == 201
    internship = Internship.objects.get(id=response.data["id"])
    assert internship.company == target_company


@pytest.mark.django_db
def test_director_without_operational_scope_cannot_create_company_proposal():
    school_year = _active_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = User.objects.create_user(
        username="director-no-scope",
        email="director-no-scope@escola.example",
        role="director",
        password="pass",
    )
    company = _company_for_course(course, school_year, nif="509999984", email="no-scope@example.com")

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.post(
        f"/api/companies/{company.uuid}/internship-proposals/",
        _proposal_payload(course),
        format="json",
    )

    assert response.status_code in {403, 404}
    assert Internship.objects.count() == 0


@pytest.mark.django_db
def test_director_cannot_create_company_proposal_outside_course_scope():
    school_year = _active_year()
    own_course = Course.objects.create(name="TIS", code="TIS")
    other_course = Course.objects.create(name="GPSI", code="GPSI")
    director = _director_with_operational_course(own_course, school_year, username="director-out-scope")
    company = _company_for_course(other_course, school_year, nif="509999985", email="fora@example.com")

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.post(
        f"/api/companies/{company.uuid}/internship-proposals/",
        _proposal_payload(other_course),
        format="json",
    )

    assert response.status_code in {403, 404}
    assert Internship.objects.count() == 0


@pytest.mark.django_db
def test_super_director_creates_company_proposal_on_behalf():
    school_year = _active_year()
    course = Course.objects.create(name="TIS", code="TIS")
    super_director = User.objects.create_user(
        username="super-proposal",
        email="super-proposal@escola.example",
        role="super_director",
        password="pass",
    )
    company = _company_for_course(course, school_year, nif="509999986", email="super-proposal@example.com")

    client = APIClient()
    client.force_authenticate(user=super_director)
    response = client.post(
        f"/api/companies/{company.uuid}/internship-proposals/",
        _proposal_payload(course),
        format="json",
        HTTP_X_ACTING_CONTEXT="super_director",
    )

    assert response.status_code == 201
    internship = Internship.objects.get(id=response.data["id"])
    assert internship.source == Internship.SOURCE_SUPER_DIRECTOR_CREATED
    assert internship.created_on_behalf_of_company is True


@pytest.mark.django_db
def test_company_with_user_sees_school_created_proposal_and_gets_notification():
    school_year = _active_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _director_with_operational_course(course, school_year, username="director-company-visible")
    company_user = User.objects.create_user(
        username="company-visible",
        email="company-visible@example.com",
        role="company",
        password="pass",
    )
    company = _company_for_course(
        course,
        school_year,
        user=company_user,
        nif="509999987",
        email="company-visible@example.com",
    )

    client = APIClient()
    client.force_authenticate(user=director)
    created = client.post(
        f"/api/companies/{company.uuid}/internship-proposals/",
        _proposal_payload(course),
        format="json",
    )
    assert created.status_code == 201

    assert Notification.objects.filter(recipient=company_user, type="proposal_created").exists()

    client.force_authenticate(user=company_user)
    listed = client.get("/api/internships/")
    assert listed.status_code == 200
    results = listed.data.get("results", listed.data)
    assert any(item["id"] == created.data["id"] for item in results)


@pytest.mark.django_db
def test_company_activation_later_sees_school_created_proposal():
    school_year = _active_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _director_with_operational_course(course, school_year, username="director-activation-visible")
    company = _company_for_course(course, school_year, nif="509999988", email="activate-later@example.com")

    client = APIClient()
    client.force_authenticate(user=director)
    created = client.post(
        f"/api/companies/{company.uuid}/internship-proposals/",
        _proposal_payload(course),
        format="json",
    )
    assert created.status_code == 201

    raw_token, _token = CompanyAccessActivationToken.issue_for_company(company, created_by=director)
    client.force_authenticate(user=None)
    activated = client.post(
        f"/api/company-access/activate/{raw_token}/",
        {"password": "strong-pass-123", "password_confirm": "strong-pass-123"},
        format="json",
    )
    assert activated.status_code == 201
    company.refresh_from_db()

    client.force_authenticate(user=company.user)
    listed = client.get("/api/internships/")
    assert listed.status_code == 200
    results = listed.data.get("results", listed.data)
    assert any(item["id"] == created.data["id"] for item in results)
