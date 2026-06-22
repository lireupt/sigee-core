from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("users", "0024_companyprofile_profile_completed"),
    ]

    operations = [
        migrations.AddField(
            model_name="companyprofile",
            name="activation_status",
            field=models.CharField(
                choices=[("onboarding_required", "Onboarding Required"), ("active", "Active")],
                default="onboarding_required",
                max_length=32,
            ),
        ),
    ]
