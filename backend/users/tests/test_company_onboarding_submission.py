import pytest
from django.core import mail
from django.test import override_settings
from rest_framework.test import APIClient

from users.models import CompanyProfile, User


@pytest.mark.django_db
@override_settings(DEFAULT_DC_EMAIL="dc@example.com")
def test_onboarding_submission_emails_sent_once():
    company = User.objects.create_user(
        username="comp",
        email="comp@example.com",
        role="company",
        password="pass",
    )
    CompanyProfile.objects.create(
        user=company,
        nif="123456789",
        legal_name="Empresa Exemplo",
        company_email="comp@example.com",
        contact_name="Ana",
        contact_email="ana@example.com",
        status=CompanyProfile.STATUS_APPROVED,
    )

    client = APIClient()
    client.force_authenticate(user=company)

    resp = client.patch("/api/companies/me/", {"phone": "220000000"}, format="json", HTTP_HOST="localhost")
    assert resp.status_code == 200
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == ["dc@example.com"]
    assert "Empresa submeteu dados finais" in mail.outbox[0].subject
    assert "comp@example.com" not in mail.outbox[0].to
    profile = CompanyProfile.objects.get(user=company)
    assert profile.onboarding_submission_notified is True
    assert profile.onboarding_submitted_at is not None

    resp2 = client.patch("/api/companies/me/", {"city": "Lisboa"}, format="json", HTTP_HOST="localhost")
    assert resp2.status_code == 200
    assert len(mail.outbox) == 1
