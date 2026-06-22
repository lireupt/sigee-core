import csv
from io import StringIO

import pytest

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from users.models import Invitation, User, StudentInvitationData


@pytest.fixture(autouse=True)
def escola_school_domain(monkeypatch):
    """Pin school-domain config to escola.example for this module."""
    monkeypatch.setenv("SIGEE_SCHOOL_EMAIL_DOMAIN", "escola.example")
    monkeypatch.setenv("SIGEE_STUDENT_EMAIL_TEMPLATE", "a{process_number}@escola.example")
    monkeypatch.setenv("SIGEE_STUDENT_EMAIL_REGEX", r"^a(?P<process_number>\d+)@escola.example$")
    monkeypatch.setenv("SIGEE_DIRECTOR_EMAIL_REGEX", r"^[a-z]+(?:\.[a-z]+)+@escola.example$")
    monkeypatch.setenv("SIGEE_TECHNICIAN_EMAIL_REGEX", r"^[a-z]+(?:-[a-z]+)+@escola.example$")
    monkeypatch.delenv("AUTH_ALLOWED_EMAIL_DOMAINS", raising=False)


class InvitationCSVTest(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="admin", email="admin@example.com", password="admin123"
        )
        self.director = User.objects.create_user(
            username="dirx", email="dirx@example.com", password="1234", role="director"
        )
        self.url = reverse("invitation-csv")

    def make_file(self, rows, fieldnames=None):
        if not fieldnames:
            fieldnames = ["email", "nome_completo", "processo", "nif"]
        io = StringIO()
        writer = csv.DictWriter(io, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
        return SimpleUploadedFile("data.csv", io.getvalue().encode("utf-8"), content_type="text/csv")

    def test_admin_upload_creates_invitations(self):
        with override_settings(LEGACY_INVITES_ENABLED=True):
            self.client.force_authenticate(user=self.admin)
            file = self.make_file([
                {"email": "a10001@escola.example", "nome_completo": "Aluno A", "processo": "1001", "nif": "123456789"},
            ])
            response = self.client.post(self.url, {"file": file}, format="multipart")
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assertTrue(Invitation.objects.filter(email="a10001@escola.example").exists())
            self.assertTrue(StudentInvitationData.objects.filter(invitation__email="a10001@escola.example").exists())

    def test_director_upload_creates_invitations(self):
        with override_settings(LEGACY_INVITES_ENABLED=True):
            self.client.force_authenticate(user=self.director)
            file = self.make_file([
                {"email": "a10003@escola.example", "nome_completo": "Aluno C", "processo": "1003", "nif": "987654321"},
            ])
            response = self.client.post(self.url, {"file": file}, format="multipart")
            self.assertEqual(response.status_code, status.HTTP_410_GONE)

    def test_role_inferred_as_student_when_missing(self):
        with override_settings(LEGACY_INVITES_ENABLED=True):
            self.client.force_authenticate(user=self.admin)
            file = self.make_file([
                {"email": "a12345@escola.example", "nome_completo": "Aluno X", "processo": "2001", "nif": "123123123"}
            ])
            resp = self.client.post(self.url, {"file": file}, format="multipart")
            self.assertEqual(resp.status_code, status.HTTP_200_OK)
            inv = Invitation.objects.get(email="a12345@escola.example")
            self.assertEqual(inv.role, "student")

    def test_non_admin_or_director_forbidden(self):
        user = User.objects.create_user(
            username="normal", email="user@example.com", password="1234", role="company"
        )
        self.client.force_authenticate(user=user)
        file = self.make_file([
            {"email": "a9999@escola.example", "nome_completo": "Aluno Inválido", "processo": "9999", "nif": "111111111"}
        ])
        response = self.client.post(self.url, {"file": file}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_upload_blocked_when_disabled(self):
        self.client.force_authenticate(user=self.admin)
        file = self.make_file([
            {"email": "a10005@escola.example", "nome_completo": "Aluno Z", "processo": "1005", "nif": "123456789"},
        ])
        response = self.client.post(self.url, {"file": file}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_410_GONE)

    def test_invalid_csv_header_returns_400(self):
        with override_settings(LEGACY_INVITES_ENABLED=True):
            self.client.force_authenticate(user=self.admin)
            file = self.make_file([
                {"email": "a@escola.example", "nome": "João", "numero": "123", "nipc": "999999999"}
            ], fieldnames=["email", "nome", "numero", "nipc"])
            response = self.client.post(self.url, {"file": file}, format="multipart")
            self.assertEqual(response.status_code, 400)
            self.assertIn("Cabeçalho do CSV inválido", response.data["detail"])

    def test_validation_errors_in_csv_rows(self):
        with override_settings(LEGACY_INVITES_ENABLED=True):
            self.client.force_authenticate(user=self.admin)
            file = self.make_file([
                {"email": "", "nome_completo": "Sem Email", "processo": "1001", "nif": "123456789"},
                {"email": "naoinst@gmail.com", "nome_completo": "Email Gmail", "processo": "1002", "nif": "123456789"},
                {"email": "a10003@escola.example", "nome_completo": "NIF Curto", "processo": "1003", "nif": "123"},
                {"email": "a10004@escola.example", "nome_completo": "Proc Letras", "processo": "10X3", "nif": "123456789"},
            ])
            response = self.client.post(self.url, {"file": file}, format="multipart")
            self.assertEqual(response.status_code, status.HTTP_200_OK)

        data = response.json()
        self.assertEqual(data["created"], 0)
        self.assertEqual(len(data["errors"]), 4)

        erros = [e["erro"] for e in data["errors"]]
        self.assertIn("Campos obrigatórios em falta.", erros)
        self.assertIn("Email inválido. Use o formato a12345@escola.example.", erros)
        self.assertIn("NIF deve ter 9 dígitos.", erros)
        self.assertIn("Número de processo deve conter apenas dígitos.", erros)
