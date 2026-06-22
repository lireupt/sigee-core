from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0050_rename_users_opera_school__ab740a_idx_users_opera_school__7af672_idx_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="studentenrollment",
            name="class_group",
            field=models.CharField(blank=True, max_length=50),
        ),
        migrations.AddField(
            model_name="studentenrollment",
            name="curricular_year",
            field=models.PositiveIntegerField(blank=True, null=True),
        ),
    ]
