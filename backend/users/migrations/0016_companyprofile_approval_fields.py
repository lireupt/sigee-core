from django.conf import settings
from django.db import migrations, models


def migrate_status_values(apps, schema_editor):
    CompanyProfile = apps.get_model("users", "CompanyProfile")
    for profile in CompanyProfile.objects.all():
        value = (profile.status or "").lower()
        if value == "validated":
            profile.status = "APPROVED"
        elif value == "pending":
            profile.status = "PENDING"
        elif value == "rejected":
            profile.status = "REJECTED"
        else:
            profile.status = "PENDING"
        profile.save(update_fields=["status"])


def reverse_status_values(apps, schema_editor):
    CompanyProfile = apps.get_model("users", "CompanyProfile")
    for profile in CompanyProfile.objects.all():
        value = (profile.status or "").upper()
        if value == "APPROVED":
            profile.status = "validated"
        elif value == "PENDING":
            profile.status = "pending"
        elif value == "REJECTED":
            profile.status = "rejected"
        profile.save(update_fields=["status"])


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0015_alter_invitation_role"),
    ]

    operations = [
        migrations.RenameField(
            model_name="companyprofile",
            old_name="estado_validacao",
            new_name="status",
        ),
        migrations.AddField(
            model_name="companyprofile",
            name="approved_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="companyprofile",
            name="approved_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=models.SET_NULL,
                related_name="approved_companies",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="companyprofile",
            name="rejection_reason",
            field=models.TextField(blank=True, null=True),
        ),
        migrations.RunPython(migrate_status_values, reverse_status_values),
        migrations.AlterField(
            model_name="companyprofile",
            name="status",
            field=models.CharField(
                choices=[
                    ("PENDING", "Pending"),
                    ("APPROVED", "Approved"),
                    ("REJECTED", "Rejected"),
                ],
                default="PENDING",
                max_length=20,
            ),
        ),
    ]
