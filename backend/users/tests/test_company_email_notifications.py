from django.core import mail
from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from users.models import User, CompanyProfile, Invitation


@override_settings(FRONTEND_BASE_URL="http://localhost:5173")
class CompanyEmailNotificationTests(APITestCase):
    def setUp(self):
        self.client = APIClient()

    def test_self_signup_sends_pending_email(self):
        payload = {
            "email": "newco@example.com",
            "password1": "StrongPass123!",
            "password2": "StrongPass123!",
            "nif": "123456789",
            "legal_name": "Empresa Nova",
            "company_email": "newco@example.com",
            "contact_name": "Ana Silva",
            "contact_email": "ana.silva@empresa.com",
        }
        resp = self.client.post("/api/companies/register/", payload, format="json")
        self.assertIn(resp.status_code, (status.HTTP_201_CREATED, status.HTTP_200_OK))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("pedido em análise", mail.outbox[0].subject.lower())
        self.assertIn("em análise", mail.outbox[0].body.lower())

    def test_invite_signup_sends_pending_email(self):
        invite = Invitation.objects.create(
            email="inv@co.com",
            role="company",
        )
        payload = {
            "invitation_token": str(invite.token),
            "nif": "123456789",
            "company_name": "ACME",
            "password1": "StrongPass123!",
            "password2": "StrongPass123!",
            "legal_name": "ACME",
            "company_email": "inv@co.com",
            "contact_name": "Ana Silva",
            "contact_email": "ana.silva@empresa.com",
        }
        resp = self.client.post("/api/companies/invite-signup/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("pedido em análise", mail.outbox[0].subject.lower())

    def test_approving_company_sends_login_link(self):
        director = User.objects.create_superuser(username="dir", email="dir@example.com", password="1234")
        company = User.objects.create_user(username="co", email="co@example.com", password="1234", role="company")
        profile = CompanyProfile.objects.create(user=company, nif="123456789", status=CompanyProfile.STATUS_PENDING)
        mail.outbox.clear()

        self.client.force_authenticate(director)
        url = reverse("validate-company", args=[profile.pk])
        resp = self.client.patch(url, {"status": "APPROVED"})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("pedido aprovado", mail.outbox[0].subject.lower())
        self.assertIn("http://localhost:5173/company/dashboard", mail.outbox[0].body)

    def test_rejecting_company_sends_reason(self):
        director = User.objects.create_superuser(username="dir2", email="dir2@example.com", password="1234")
        company = User.objects.create_user(username="co2", email="co2@example.com", password="1234", role="company")
        profile = CompanyProfile.objects.create(user=company, nif="987654321", status=CompanyProfile.STATUS_PENDING)
        mail.outbox.clear()

        self.client.force_authenticate(director)
        url = reverse("validate-company", args=[profile.pk])
        resp = self.client.patch(url, {"status": "REJECTED", "rejection_reason": "Dados incompletos"})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("pedido recusado", mail.outbox[0].subject.lower())
        self.assertIn("Dados incompletos", mail.outbox[0].body)

    def test_no_email_when_status_unchanged(self):
        director = User.objects.create_superuser(username="dir3", email="dir3@example.com", password="1234")
        company = User.objects.create_user(username="co3", email="co3@example.com", password="1234", role="company")
        profile = CompanyProfile.objects.create(
            user=company,
            nif="111222333",
            status=CompanyProfile.STATUS_PENDING,
        )
        mail.outbox.clear()

        self.client.force_authenticate(director)
        url = reverse("validate-company", args=[profile.pk])
        resp = self.client.patch(url, {"status": "APPROVED"})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 1)

        resp = self.client.patch(url, {"status": "APPROVED"})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 1)
