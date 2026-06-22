import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.utils import timezone


def backfill_access_status(apps, schema_editor):
    CompanyProfile = apps.get_model("users", "CompanyProfile")
    CompanyProfile.objects.filter(user__isnull=False).update(
        access_status="active_with_account",
        access_activated_at=timezone.now(),
    )
    CompanyProfile.objects.filter(user__isnull=True).update(access_status="managed_by_school")


class Migration(migrations.Migration):
    dependencies = [
        ("users", "0087_alter_invite_role_alter_invite_target_role"),
    ]

    operations = [
        migrations.AlterField(
            model_name="companyprofile",
            name="user",
            field=models.OneToOneField(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="company_profile",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="companyprofile",
            name="access_status",
            field=models.CharField(
                choices=[
                    ("managed_by_school", "Managed by School"),
                    ("activation_pending", "Activation Pending"),
                    ("active_with_account", "Active With Account"),
                    ("disabled", "Disabled"),
                ],
                db_index=True,
                default="active_with_account",
                max_length=32,
            ),
        ),
        migrations.AddField(
            model_name="companyprofile",
            name="access_activated_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="companyprofile",
            name="managed_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="managed_companies",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.CreateModel(
            name="CompanyAccessActivationToken",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("token_hash", models.CharField(max_length=64, unique=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("expires_at", models.DateTimeField()),
                ("used_at", models.DateTimeField(blank=True, null=True)),
                (
                    "company",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="access_activation_tokens",
                        to="users.companyprofile",
                    ),
                ),
                (
                    "created_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="company_access_activation_tokens_created",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": ["-created_at"],
                "indexes": [
                    models.Index(fields=["company", "created_at"], name="users_compa_company_90dac3_idx"),
                    models.Index(fields=["expires_at", "used_at"], name="users_compa_expires_8022fa_idx"),
                ],
            },
        ),
        migrations.RunPython(backfill_access_status, migrations.RunPython.noop),
    ]
