from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0052_notification"),
    ]

    operations = [
        migrations.CreateModel(
            name="CompanyCourseScope",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("is_active", models.BooleanField(default=True)),
                ("notes", models.TextField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "company",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="company_course_scopes",
                        to="users.companyprofile",
                    ),
                ),
                (
                    "course",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="company_course_scopes",
                        to="users.course",
                    ),
                ),
                (
                    "school_year",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="company_course_scopes",
                        to="users.schoolyear",
                    ),
                ),
            ],
        ),
        migrations.AddConstraint(
            model_name="companycoursescope",
            constraint=models.UniqueConstraint(
                fields=("company", "course", "school_year"),
                name="uniq_company_course_scope_year",
            ),
        ),
        migrations.AddIndex(
            model_name="companycoursescope",
            index=models.Index(
                fields=["company", "school_year", "is_active"],
                name="users_compa_compan_f8c8ce_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="companycoursescope",
            index=models.Index(
                fields=["course", "school_year", "is_active"],
                name="users_compa_course_4c59a2_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="companycoursescope",
            index=models.Index(
                fields=["school_year", "is_active"],
                name="users_compa_school__5341b9_idx",
            ),
        ),
    ]
