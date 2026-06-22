from django.urls import reverse
from rest_framework.test import APITestCase
from rest_framework import status
from users.models import CompanyCourse, CompanyProfile, Course, DirectorCourse, DirectorProfile, User

class CompanyProfileValidationTests(APITestCase):
    def setUp(self):
        self.director = User.objects.create_user(username="dir", email="dir@example.com", password="1234", role="director")
        self.super_director = User.objects.create_user(username="super", email="super@example.com", password="1234", role="super_director")
        self.platform_admin = User.objects.create_user(
            username="plat",
            email="plat@example.com",
            password="1234",
            role="platform_admin",
        )
        self.company_user = User.objects.create_user(username="comp", email="comp@example.com", password="1234", role="company")
        self.course = Course.objects.create(name="GPSI", code="GPSI")
        self.other_course = Course.objects.create(name="TIS", code="TIS")
        director_profile = DirectorProfile.objects.create(user=self.director)
        DirectorCourse.objects.create(director=director_profile, course=self.course, is_active=True)

        self.profile = CompanyProfile.objects.create(
            user=self.company_user,
            nif="509999999",
            nome_empresa="Empresa Teste",
            status=CompanyProfile.STATUS_PENDING,
            tipo_validacao="manual"
        )
        CompanyCourse.objects.create(company=self.profile, course=self.course, is_active=True)

    def test_super_director_can_validate_company(self):
        self.client.force_authenticate(self.super_director)
        url = reverse("validate-company", args=[self.profile.pk])
        response = self.client.patch(url, {"status": "APPROVED"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.status, CompanyProfile.STATUS_APPROVED)
        self.assertIsNotNone(self.profile.approved_at)
        self.assertEqual(self.profile.approved_by, self.super_director)


    def test_super_director_can_reject_company(self):
        self.client.force_authenticate(self.super_director)
        url = reverse("validate-company", args=[self.profile.pk])
        response = self.client.patch(url, {"status": "REJECTED", "rejection_reason": "Incomplete data"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.status, CompanyProfile.STATUS_REJECTED)
        self.assertEqual(self.profile.rejection_reason, "Incomplete data")

    def test_company_cannot_validate_itself(self):
        self.client.force_authenticate(self.company_user)
        url = reverse("validate-company", args=[self.profile.pk])
        response = self.client.patch(url, {"status": "APPROVED"})
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_invalid_estado_returns_400(self):
        self.client.force_authenticate(self.super_director)
        url = reverse("validate-company", args=[self.profile.pk])
        response = self.client.patch(url, {"status": "invalid_value"})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_unauthenticated_user_cannot_validate(self):
        url = reverse("validate-company", args=[self.profile.pk])
        response = self.client.patch(url, {"status": "APPROVED"})
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_platform_admin_cannot_validate_company(self):
        self.client.force_authenticate(self.platform_admin)
        url = reverse("validate-company", args=[self.profile.pk])
        response = self.client.patch(url, {"status": "APPROVED"})
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_director_cannot_validate_company_even_inside_scope(self):
        self.client.force_authenticate(self.director)
        url = reverse("validate-company", args=[self.profile.pk])
        response = self.client.patch(url, {"status": "APPROVED"})
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_super_director_can_validate_company_outside_director_scope(self):
        outside_user = User.objects.create_user(
            username="comp2",
            email="comp2@example.com",
            password="1234",
            role="company",
        )
        outside_profile = CompanyProfile.objects.create(
            user=outside_user,
            nif="501111111",
            nome_empresa="Empresa Fora Scope",
            status=CompanyProfile.STATUS_PENDING,
            tipo_validacao="manual",
        )
        CompanyCourse.objects.create(company=outside_profile, course=self.other_course, is_active=True)

        self.client.force_authenticate(self.super_director)
        url = reverse("validate-company", args=[outside_profile.pk])
        response = self.client.patch(url, {"status": "APPROVED"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
