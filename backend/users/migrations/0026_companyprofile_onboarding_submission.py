from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("users", "0025_companyprofile_activation_status"),
    ]

    operations = [
        migrations.AddField(
            model_name="companyprofile",
            name="onboarding_submitted_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="companyprofile",
            name="onboarding_submission_notified",
            field=models.BooleanField(default=False),
        ),
    ]
