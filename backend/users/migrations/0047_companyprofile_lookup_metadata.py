from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0046_alter_rolechangelog_new_role_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="companyprofile",
            name="data_origin",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddField(
            model_name="companyprofile",
            name="lookup_meta",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
