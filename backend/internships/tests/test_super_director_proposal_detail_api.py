from datetime import date

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import Internship
from tests.helpers.director_scope import assign_super_director_to_course
from users.models import CompanyProfile, Course, SchoolYear, User


@pytest.mark.django_db
def test_super_director_proposal_detail_is_restricted_and_read_only():
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    visible_course = Course.objects.create(name="Informática", code="INF")
    super_director = User.objects.create_user(
        username="proposal_supervisor",
        email="proposal_supervisor@example.com",
        password="pass",
        role="super_director",
    )
    assign_super_director_to_course(super_director, visible_course)

    company_user = User.objects.create_user(
        username="proposal_company",
        email="proposal_company@example.com",
        password="pass",
        role="company",
    )
    company = CompanyProfile.objects.create(
        user=company_user,
        nif="509887766",
        legal_name="Empresa de Teste",
        company_email="company@example.com",
        contact_name="Contacto",
        contact_email="contact@example.com",
        status=CompanyProfile.STATUS_APPROVED,
    )
    visible = Internship.objects.create(
        company=company,
        course=visible_course,
        school_year=school_year,
        title="Proposta visível",
        description="Detalhes completos",
        location="Cidade Exemplo",
        slots=2,
    )
    client = APIClient()
    client.force_authenticate(super_director)
    headers = {"HTTP_X_ACTING_CONTEXT": "super_director"}

    response = client.get(
        f"/api/super-director/internships/{visible.pk}/",
        {"school_year": school_year.code},
        **headers,
    )
    assert response.status_code == status.HTTP_200_OK
    assert response.data["title"] == "Proposta visível"
    assert response.data["location"] == "Cidade Exemplo"

    response = client.patch(
        f"/api/super-director/internships/{visible.pk}/",
        {"title": "Alterada"},
        format="json",
        **headers,
    )
    assert response.status_code == status.HTTP_405_METHOD_NOT_ALLOWED
    visible.refresh_from_db()
    assert visible.title == "Proposta visível"

    company_client = APIClient()
    company_client.force_authenticate(company_user)
    response = company_client.get(
        f"/api/super-director/internships/{visible.pk}/",
        {"school_year": school_year.code},
    )
    assert response.status_code == status.HTTP_403_FORBIDDEN
