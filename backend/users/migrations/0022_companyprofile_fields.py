import uuid

from django.db import migrations, models


def populate_companyprofile_uuid(apps, schema_editor):
    CompanyProfile = apps.get_model("users", "CompanyProfile")
    for profile in CompanyProfile.objects.filter(uuid__isnull=True):
        profile.uuid = uuid.uuid4()
        profile.save(update_fields=["uuid"])


class Migration(migrations.Migration):
    dependencies = [
        ("users", "0021_rename_users_logi_user_id_29ce0a_idx_users_login_user_id_015fb1_idx_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="companyprofile",
            name="uuid",
            field=models.UUIDField(default=uuid.uuid4, editable=False, null=True, unique=True),
        ),
        migrations.RunPython(populate_companyprofile_uuid, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="companyprofile",
            name="uuid",
            field=models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
        ),
        migrations.AddField(
            model_name="companyprofile",
            name="name",
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.AddField(
            model_name="companyprofile",
            name="trade_name",
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.AddField(
            model_name="companyprofile",
            name="email",
            field=models.EmailField(blank=True, max_length=254),
        ),
        migrations.AddField(
            model_name="companyprofile",
            name="phone",
            field=models.CharField(blank=True, max_length=50),
        ),
        migrations.AddField(
            model_name="companyprofile",
            name="website",
            field=models.URLField(blank=True),
        ),
        migrations.AddField(
            model_name="companyprofile",
            name="address_line",
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.AddField(
            model_name="companyprofile",
            name="postal_code",
            field=models.CharField(blank=True, max_length=20),
        ),
        migrations.AddField(
            model_name="companyprofile",
            name="city",
            field=models.CharField(blank=True, max_length=100),
        ),
        migrations.AddField(
            model_name="companyprofile",
            name="description",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="companyprofile",
            name="created_at",
            field=models.DateTimeField(auto_now_add=True, null=True),
        ),
        migrations.AddField(
            model_name="companyprofile",
            name="updated_at",
            field=models.DateTimeField(auto_now=True, null=True),
        ),
    ]
