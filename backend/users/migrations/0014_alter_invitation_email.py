from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0013_invitation_expires_at_revoked_at"),
    ]

    operations = [
        migrations.AlterField(
            model_name="invitation",
            name="email",
            field=models.EmailField(max_length=254),
        ),
    ]
