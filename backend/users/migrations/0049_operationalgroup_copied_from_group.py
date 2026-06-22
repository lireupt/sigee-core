from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("users", "0048_operational_groups"),
    ]

    operations = [
        migrations.AddField(
            model_name="operationalgroup",
            name="copied_from_group",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=models.SET_NULL,
                related_name="copied_groups",
                to="users.operationalgroup",
            ),
        ),
        migrations.AddIndex(
            model_name="operationalgroup",
            index=models.Index(fields=["copied_from_group"], name="users_opera_copied__9d93d8_idx"),
        ),
    ]
