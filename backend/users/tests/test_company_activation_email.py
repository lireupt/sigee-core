import pytest
from django.core import mail
from rest_framework.test import APIClient

from users.models import CompanyProfile, User, SchoolYear


@pytest.mark.django_db
def test_activation_email_sent_once_on_transition():
    SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-07-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    company = User.objects.create_user(
        username="comp",
        email="comp@example.com",
        role="company",
        password="pass",
    )
    super_director = User.objects.create_user(
        username="sdir",
        email="sdir@example.com",
        role="super_director",
        password="pass",
    )
    profile = CompanyProfile.objects.create(
        user=company,
        nif="987654321",
        legal_name="Empresa Ativa",
        company_email="empresa@example.com",
        contact_name="Ana",
        contact_email="ana@example.com",
        phone="210000000",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ONBOARDING,
    )

    client = APIClient()
    client.force_authenticate(user=super_director)
    resp = client.patch(
        f"/api/companies/{profile.uuid}/activate/",
        {},
        format="json",
    )
    assert resp.status_code == 200
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == ["empresa@example.com"]

    resp2 = client.patch(
        f"/api/companies/{profile.uuid}/activate/",
        {},
        format="json",
    )
    assert resp2.status_code == 200
    assert len(mail.outbox) == 1
