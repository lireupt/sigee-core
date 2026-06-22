from django.urls import reverse
from rest_framework.test import APITestCase
from django.contrib.sites.models import Site
from users.models import User
from tests.helpers.api_errors import assert_field_error


class CompanyRegistrationTest(APITestCase):
    def test_company_can_register(self):
        data = {
            "email": "empresa@example.com",
            "password1": "Segura123!",
            "password2": "Segura123!",
            "nif": "501964843",
            "legal_name": "Empresa Exemplo",
            "company_email": "empresa@example.com",
            "contact_name": "Ana Silva",
            "contact_email": "ana.silva@empresa.com",
        }

        resp = self.client.post("/companies/register/", data)

        self.assertEqual(resp.status_code, 201)

        # Confirma diretamente na base de dados
        user = User.objects.get(email=data["email"])
        self.assertEqual(user.role, "company")

    def test_duplicate_nif_returns_400(self):
        existing_user = User.objects.create_user(
            username="existing",
            email="existing@example.com",
            password="pass1234",
            role="company",
        )
        from users.models import CompanyProfile

        CompanyProfile.objects.create(user=existing_user, nif="501964843", status=CompanyProfile.STATUS_APPROVED)

        data = {
            "email": "outra@example.com",
            "password1": "Segura123!",
            "password2": "Segura123!",
            "nif": "501964843",
            "legal_name": "Empresa Exemplo",
            "company_email": "outra@example.com",
            "contact_name": "Ana Silva",
            "contact_email": "ana.silva@empresa.com",
        }
        resp = self.client.post("/companies/register/", data)
        self.assertEqual(resp.status_code, 400)
        errors = assert_field_error(resp, "nif")
        self.assertIn("O NIF já existe associado", errors[0])

    def test_duplicate_email_returns_400(self):
        User.objects.create_user(
            username="existing_email_company",
            email="existing-email@example.com",
            password="pass1234",
            role="company",
        )

        data = {
            "email": "existing-email@example.com",
            "password1": "Segura123!",
            "password2": "Segura123!",
            "nif": "501964844",
            "legal_name": "Empresa Exemplo",
            "company_email": "existing-email@example.com",
            "contact_name": "Ana Silva",
            "contact_email": "ana.silva@empresa.com",
        }
        resp = self.client.post("/companies/register/", data)
        self.assertEqual(resp.status_code, 400)
        errors = assert_field_error(resp, "email")
        self.assertIn("Já existe uma conta com este email", errors[0])

    def test_username_autofilled_and_unique(self):
        data1 = {
            "email": "empresa1@example.com",
            "password1": "Segura123!",
            "password2": "Segura123!",
            "nif": "501964843",
            "legal_name": "Empresa Um",
            "company_email": "empresa1@example.com",
            "contact_name": "Ana Silva",
            "contact_email": "ana.silva@empresa.com",
        }
        resp1 = self.client.post("/companies/register/", data1)
        self.assertEqual(resp1.status_code, 201)
        user1 = User.objects.get(email=data1["email"])

        data2 = {
            "email": "empresa2@example.com",
            "password1": "Segura123!",
            "password2": "Segura123!",
            "nif": "509350616",
            "legal_name": "Empresa Dois",
            "company_email": "empresa2@example.com",
            "contact_name": "Ana Silva",
            "contact_email": "ana.silva@empresa.com",
        }
        resp2 = self.client.post("/companies/register/", data2)
        self.assertEqual(resp2.status_code, 201)
        user2 = User.objects.get(email=data2["email"])

        self.assertNotEqual(user1.username, user2.username)

    def test_cannot_send_role(self):
        """
        Se o payload trouxer 'role', o endpoint rejeita com 400.
        """
        url = reverse("company-register")
        data = {
            "username": "intruso",
            "email": "intruso@example.com",
            "password1": "StrongPass123",
            "password2": "StrongPass123",
            "role": "director",          # tentativa de aldrabar
        }
        resp = self.client.post(url, data)
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(User.objects.filter(username="intruso").exists())


class CompanyRegistrationEmailTest(APITestCase):
    ...

    def test_school_email_rejected(self):
        url = reverse("company-register")
        data = {
            "username": "bad",
            "email": "bad@alunos.univ.pt",
            "password1": "StrongPass123",
            "password2": "StrongPass123",
            "nif": "501964843",
            "legal_name": "Empresa Exemplo",
            "company_email": "bad@alunos.univ.pt",
            "contact_name": "Ana Silva",
            "contact_email": "ana.silva@empresa.com",
        }
        resp = self.client.post(url, data)
        self.assertEqual(resp.status_code, 400)
        errors = assert_field_error(resp, "email")
        self.assertIn("Utilize o botão 'Entrar com Google'", errors[0])
