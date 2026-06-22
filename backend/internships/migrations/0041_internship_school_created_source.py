from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("internships", "0040_ensure_assignment_operational_state_index"),
    ]

    operations = [
        migrations.AddField(
            model_name="internship",
            name="created_by_context",
            field=models.CharField(blank=True, max_length=64),
        ),
        migrations.AddField(
            model_name="internship",
            name="created_on_behalf_of_company",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="internship",
            name="source",
            field=models.CharField(
                choices=[
                    ("company_created", "Company created"),
                    ("company_tutor_created", "Company tutor created"),
                    ("director_created", "Director created"),
                    ("super_director_created", "Super director created"),
                ],
                default="company_created",
                max_length=40,
            ),
        ),
    ]
