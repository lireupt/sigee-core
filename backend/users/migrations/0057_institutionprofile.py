from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0056_companyschoolyearactivation"),
    ]

    operations = [
        migrations.CreateModel(
            name="InstitutionProfile",
            fields=[
                ("id", models.PositiveSmallIntegerField(default=1, editable=False, primary_key=True, serialize=False)),
                ("institution_name", models.CharField(blank=True, max_length=255)),
                ("phone", models.CharField(blank=True, max_length=30)),
                ("institutional_email", models.EmailField(blank=True, max_length=254)),
                ("address", models.CharField(blank=True, max_length=255)),
                ("logo_url", models.URLField(blank=True)),
                ("website", models.URLField(blank=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "verbose_name": "Perfil institucional",
                "verbose_name_plural": "Perfil institucional",
            },
        ),
    ]
