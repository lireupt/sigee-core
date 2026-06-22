import pytest

from django.urls import reverse
from rest_framework.test import APITestCase
from django.test import override_settings
from rest_framework import status
from users.models import Invitation, User
from tests.helpers.api_errors import assert_field_error


@pytest.fixture(autouse=True)
def escola_school_domain(monkeypatch):
    """Pin school-domain config to escola.example for this module."""
    monkeypatch.setenv("SIGEE_SCHOOL_EMAIL_DOMAIN", "escola.example")
    monkeypatch.setenv("SIGEE_STUDENT_EMAIL_TEMPLATE", "a{process_number}@escola.example")
    monkeypatch.setenv("SIGEE_STUDENT_EMAIL_REGEX", r"^a(?P<process_number>\d+)@escola.example$")
    monkeypatch.setenv("SIGEE_DIRECTOR_EMAIL_REGEX", r"^[a-z]+(?:\.[a-z]+)+@escola.example$")
    monkeypatch.setenv("SIGEE_TECHNICIAN_EMAIL_REGEX", r"^[a-z]+(?:-[a-z]+)+@escola.example$")
    monkeypatch.delenv("AUTH_ALLOWED_EMAIL_DOMAINS", raising=False)


@override_settings(LEGACY_INVITES_ENABLED=True)
class InvitationApiTest(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="admin", email="admin@example.com", password="admin123"
        )
        self.url = reverse("invitation-create")

    def test_admin_can_create_invitation(self):
        self.client.force_authenticate(user=self.admin)
        data = {"email": "joao.silva@escola.example", "target_role": "course_director"}
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(Invitation.objects.filter(email="joao.silva@escola.example").exists())

    def test_invitation_requires_role(self):
        self.client.force_authenticate(user=self.admin)
        data = {"email": "semrole@escola.example"}
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        assert_field_error(response, "role")

    def test_invitation_duplicate_email_returns_409(self):
        self.client.force_authenticate(user=self.admin)
        User.objects.create_user(username="existing", email="joao.silva@escola.example", password="pass", role="director")
        data = {"email": "joao.silva@escola.example", "target_role": "course_director"}
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertIn("Já existe uma conta com este email", response.data.get("detail", ""))

    def test_invitation_active_exists_returns_409(self):
        self.client.force_authenticate(user=self.admin)
        Invitation.objects.create(email="ana.santos@escola.example", role="director")
        data = {"email": "ana.santos@escola.example", "target_role": "course_director"}
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertIn("Já existe um convite ativo", response.data.get("detail", ""))

    def test_non_admin_cannot_create_invitation(self):
        user = User.objects.create_user(
            username="normal", email="user@example.com", password="1234", role="company"
        )
        self.client.force_authenticate(user=user)
        data = {"email": "aluno@escola.example", "role": "student"}
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_director_can_create_invitation(self):
        director = User.objects.create_user(
            username="dir", email="dir@example.com", password="dirpass", role="director"
        )
        self.client.force_authenticate(user=director)
        data = {"email": "maria.silva@escola.example", "target_role": "course_director"}
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, status.HTTP_410_GONE)

    def test_invitation_token_is_unique(self):
        self.client.force_authenticate(user=self.admin)
        data = {"email": "joao.silva@escola.example", "target_role": "course_director"}
        r1 = self.client.post(self.url, data)
        r2 = self.client.post(self.url, data)
        self.assertEqual(r1.status_code, 201)
        self.assertEqual(r2.status_code, status.HTTP_409_CONFLICT)

    def test_super_director_can_invite_director(self):
        sd = User.objects.create_user(username="sup", email="sup@example.com", password="1234", role="super_director")
        self.client.force_authenticate(user=sd)
        data = {"email": "ana.santos@escola.example", "target_role": "course_director"}
        resp = self.client.post(self.url, data)
        self.assertEqual(resp.status_code, status.HTTP_410_GONE)

    def test_director_cannot_invite_director(self):
        director = User.objects.create_user(username="dir2", email="dir2@example.com", password="1234", role="director")
        self.client.force_authenticate(user=director)
        data = {"email": "maria.santos@escola.example", "target_role": "course_director"}
        resp = self.client.post(self.url, data)
        self.assertEqual(resp.status_code, status.HTTP_410_GONE)


@override_settings(LEGACY_INVITES_ENABLED=False)
class InvitationApiBlockedTest(APITestCase):
    def test_admin_cannot_create_invitation_when_disabled(self):
        admin = User.objects.create_superuser(
            username="admin2", email="admin2@example.com", password="admin123"
        )
        self.client.force_authenticate(user=admin)
        url = reverse("invitation-create")
        data = {"email": "joao.silva@escola.example", "target_role": "course_director"}
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, status.HTTP_410_GONE)

class InvitationSessionStoreTest(APITestCase):
    def setUp(self):
        self.invitation = Invitation.objects.create(
            email="store@test.com",
            role="student",
        )
        self.url = reverse(
            "invitation-session-store", args=[self.invitation.token]
        )

    def test_token_stored_in_session(self):
        self.client.cookies["XSRF-TOKEN"] = "xsrf-test-token"
        response = self.client.post(self.url, HTTP_X_XSRF_TOKEN="xsrf-test-token")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            self.client.session.get("invitation_token"),
            str(self.invitation.token),
        )
