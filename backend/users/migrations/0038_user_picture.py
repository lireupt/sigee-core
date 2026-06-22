from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0037_invite_target_role_and_courses"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="picture",
            field=models.URLField(blank=True, max_length=500, null=True),
        ),
    ]
