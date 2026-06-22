from django.db import migrations, models


def forwards_copy_profile_fields(apps, schema_editor):
    CompanyProfile = apps.get_model("users", "CompanyProfile")
    for profile in CompanyProfile.objects.all():
        update_fields = []
        if not getattr(profile, "legal_name", ""):
            if getattr(profile, "name", ""):
                profile.legal_name = profile.name
                update_fields.append("legal_name")
            elif getattr(profile, "nome_empresa", ""):
                profile.legal_name = profile.nome_empresa
                update_fields.append("legal_name")
        if not getattr(profile, "company_email", "") and getattr(profile, "email", ""):
            profile.company_email = profile.email
            update_fields.append("company_email")
        if update_fields:
            profile.save(update_fields=update_fields)


class Migration(migrations.Migration):
    dependencies = [
        ("users", "0022_companyprofile_fields"),
    ]

    operations = [
        migrations.AddField(
            model_name="companyprofile",
            name="legal_name",
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.AddField(
            model_name="companyprofile",
            name="company_email",
            field=models.EmailField(blank=True, max_length=254),
        ),
        migrations.AddField(
            model_name="companyprofile",
            name="mobile",
            field=models.CharField(blank=True, max_length=50),
        ),
        migrations.AddField(
            model_name="companyprofile",
            name="contact_name",
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.AddField(
            model_name="companyprofile",
            name="contact_role",
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.AddField(
            model_name="companyprofile",
            name="contact_email",
            field=models.EmailField(blank=True, max_length=254),
        ),
        migrations.AddField(
            model_name="companyprofile",
            name="contact_mobile",
            field=models.CharField(blank=True, max_length=50),
        ),
        migrations.RunPython(forwards_copy_profile_fields, migrations.RunPython.noop),
    ]
