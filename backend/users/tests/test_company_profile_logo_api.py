import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework import status
from rest_framework.test import APITestCase

from users.models import CompanyProfile, User


class CompanyProfileLogoApiTests(APITestCase):
    def setUp(self):
        self.media_root = tempfile.mkdtemp()
        self.settings_override = self.settings(MEDIA_ROOT=self.media_root)
        self.settings_override.enable()

        self.user = User.objects.create_user(
            username="company_logo",
            email="company.logo@example.com",
            password="pass1234",
            role="company",
        )
        self.profile = CompanyProfile.objects.create(
            user=self.user,
            nif="509999999",
            legal_name="Empresa Logo",
            company_email="company.logo@example.com",
            contact_name="Ana Silva",
            contact_email="ana.silva@example.com",
        )
        self.client.force_authenticate(self.user)

    def tearDown(self):
        self.settings_override.disable()
        shutil.rmtree(self.media_root, ignore_errors=True)

    def test_company_profile_returns_empty_logo_url_when_logo_missing(self):
        response = self.client.get("/api/companies/me/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["logo_url"], "")

    def test_company_can_upload_logo_and_read_it_back(self):
        # Minimal valid PNG (8-byte signature + IHDR + IDAT + IEND) so the
        # upload security validator accepts the bytes as a real PNG.
        png_bytes = (
            b"\x89PNG\r\n\x1a\n"
            b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
            b"\x00\x00\x00\rIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        upload = SimpleUploadedFile("logo.png", png_bytes, content_type="image/png")

        response = self.client.patch(
            "/api/companies/me/",
            {"logo": upload},
            format="multipart",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.profile.refresh_from_db()
        self.assertTrue(bool(self.profile.logo))
        self.assertIn("/media/company_logos/", response.data["logo_url"])

        get_response = self.client.get("/api/companies/me/")
        self.assertEqual(get_response.status_code, status.HTTP_200_OK)
        self.assertIn("/media/company_logos/", get_response.data["logo_url"])

    def test_company_can_remove_logo(self):
        self.profile.logo = SimpleUploadedFile("logo.webp", b"fake-image-bytes", content_type="image/webp")
        self.profile.save(update_fields=["logo"])

        response = self.client.patch(
            "/api/companies/me/",
            {"remove_logo": "true"},
            format="multipart",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.profile.refresh_from_db()
        self.assertFalse(bool(self.profile.logo))
        self.assertEqual(response.data["logo_url"], "")
