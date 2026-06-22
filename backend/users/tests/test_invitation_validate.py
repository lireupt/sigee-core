from django.urls import reverse
from rest_framework.test import APITestCase
from rest_framework import status
from users.models import Invitation

class InvitationValidateTest(APITestCase):
    def setUp(self):
        self.inv = Invitation.objects.create(email="a@escola.example", role="student")
        self.url = reverse("invitation-validate", args=[self.inv.token])

    def test_valid_token_returns_data(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["email"], "a@escola.example")
        # O convite não deve ser marcado como aceite apenas com a validação
        self.inv.refresh_from_db()
        self.assertFalse(self.inv.accepted)

    def test_invalid_token_returns_404(self):
        url = reverse("invitation-validate", args=["12345678-1234-1234-1234-123456789abc"])
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
