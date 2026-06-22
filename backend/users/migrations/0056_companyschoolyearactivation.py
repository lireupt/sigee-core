from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0055_rename_users_compa_compan_f8c8ce_idx_users_compa_company_48a84c_idx_and_more"),
    ]

    operations = [
        migrations.CreateModel(
            name="CompanySchoolYearActivation",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("is_active", models.BooleanField(default=True)),
                ("activated_at", models.DateTimeField(blank=True, null=True)),
                ("activation_email_sent_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "activated_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="company_school_year_activations",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "company",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="school_year_activations",
                        to="users.companyprofile",
                    ),
                ),
                (
                    "school_year",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="company_activations",
                        to="users.schoolyear",
                    ),
                ),
            ],
            options={
                "indexes": [
                    models.Index(fields=["company", "school_year", "is_active"], name="users_compa_company_f43e33_idx"),
                    models.Index(fields=["school_year", "is_active"], name="users_compa_school__8b7ca2_idx"),
                ],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("company", "school_year"),
                        name="uniq_company_school_year_activation",
                    )
                ],
            },
        ),
    ]
