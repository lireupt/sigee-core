from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0060_rename_users_schoo_respons_6786b8_idx_users_schoo_respons_2cfa86_idx_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="companyprofile",
            name="requested_areas",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="companyprofile",
            name="requested_course_ids",
            field=models.JSONField(blank=True, default=list),
        ),
    ]
