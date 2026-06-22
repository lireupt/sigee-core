from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0026_companyprofile_onboarding_submission"),
    ]

    operations = [
        migrations.AddField(
            model_name="companyprofile",
            name="pending_email_sent_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="companyprofile",
            name="onboarding_dc_emailed_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="companyprofile",
            name="activation_email_sent_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="companyprofile",
            name="approved_email_sent_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="companyprofile",
            name="rejected_email_sent_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
