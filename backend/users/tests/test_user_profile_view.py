from rest_framework.test import APITestCase
from users.models import User, CompanyProfile

class UserProfileViewTest(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="company",
            email="company@example.com",
            password="pass",
            role="company",
        )
        CompanyProfile.objects.create(user=self.user, nif="123456789")
        self.client.force_authenticate(user=self.user)

    def test_returns_profile_data(self):
        resp = self.client.get('/api/user-profile/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["email"], "company@example.com")
        self.assertEqual(resp.data["role"], "company")
        self.assertEqual(resp.data["profile_type"], "company")