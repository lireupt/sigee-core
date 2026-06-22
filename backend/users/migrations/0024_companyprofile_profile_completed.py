from django.db import migrations, models


def compute_completion(apps, schema_editor):
    CompanyProfile = apps.get_model("users", "CompanyProfile")
    for profile in CompanyProfile.objects.all():
        required = [
            profile.nif,
            profile.legal_name,
            profile.company_email,
            profile.contact_name,
            profile.contact_email,
        ]
        has_address = bool(profile.address_line and profile.city)
        has_phone = bool(profile.phone or profile.mobile)
        profile.profile_completed = all(required) and (has_address or has_phone)
        profile.save(update_fields=["profile_completed"])


class Migration(migrations.Migration):
    dependencies = [
        ("users", "0023_companyprofile_profile_fields"),
    ]

    operations = [
        migrations.AddField(
            model_name="companyprofile",
            name="profile_completed",
            field=models.BooleanField(default=False),
        ),
        migrations.RunPython(compute_completion, migrations.RunPython.noop),
    ]
