from django.test import TestCase
from django.urls import reverse
from django.core import mail

from users.models import CompanyProfile, DomainEvent, PasswordResetAudit, PasswordResetToken, User


class CompanyProfileAdminActionTests(TestCase):
    def setUp(self):
        self.admin_user = User.objects.create_superuser(
            username="admin",
            email="admin@example.com",
            password="adminpass",
        )
        self.company_user = User.objects.create_user(
            username="co",
            email="co@example.com",
            role="company",
            password="compass",
        )
        self.profile = CompanyProfile.objects.create(
            user=self.company_user,
            nif="123456789",
            status=CompanyProfile.STATUS_PENDING,
        )

    def test_admin_action_approve_sets_fields(self):
        self.client.force_login(self.admin_user)
        url = reverse("admin:users_companyprofile_changelist")
        response = self.client.post(
            url,
            {
                "action": "approve_companies",
                "_selected_action": [self.profile.pk],
            },
            follow=True,
        )
        self.profile.refresh_from_db()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.profile.status, CompanyProfile.STATUS_APPROVED)
        self.assertEqual(self.profile.approved_by, self.admin_user)
        self.assertIsNotNone(self.profile.approved_at)
        self.assertEqual(self.profile.rejection_reason, "")
        event = DomainEvent.objects.filter(event_type="company_validated", entity_id=str(self.profile.pk)).order_by("-occurred_at").first()
        self.assertIsNotNone(event)
        self.assertEqual(event.metadata.get("to_status"), CompanyProfile.STATUS_APPROVED)

    def test_admin_action_reject_sets_reason(self):
        self.client.force_login(self.admin_user)
        url = reverse("admin:users_companyprofile_changelist")
        response = self.client.post(
            url,
            {
                "action": "reject_companies",
                "_selected_action": [self.profile.pk],
                "rejection_reason": "Missing documents",
            },
            follow=True,
        )

        self.profile.refresh_from_db()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.profile.status, CompanyProfile.STATUS_REJECTED)
        self.assertEqual(self.profile.rejection_reason, "Missing documents")
        self.assertIsNone(self.profile.approved_at)
        self.assertIsNone(self.profile.approved_by)
        event = DomainEvent.objects.filter(event_type="company_validated", entity_id=str(self.profile.pk)).order_by("-occurred_at").first()
        self.assertIsNotNone(event)
        self.assertEqual(event.metadata.get("to_status"), CompanyProfile.STATUS_REJECTED)

    def test_admin_action_send_password_reset_email(self):
        self.client.force_login(self.admin_user)
        mail.outbox.clear()
        url = reverse("admin:users_companyprofile_changelist")
        response = self.client.post(
            url,
            {
                "action": "send_password_reset_emails",
                "_selected_action": [self.profile.pk],
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(PasswordResetToken.objects.filter(user=self.company_user).exists())
        self.assertTrue(
            PasswordResetAudit.objects.filter(
                user=self.company_user,
                triggered_by=self.admin_user,
                source="admin_action",
            ).exists()
        )
        self.assertEqual(len(mail.outbox), 1)
