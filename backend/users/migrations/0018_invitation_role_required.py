from django.db import migrations, models
from django.utils import timezone


def fix_invitation_roles(apps, schema_editor):
    Invitation = apps.get_model("users", "Invitation")
    now = timezone.now()
    school_domain = "@escola.example"

    for invitation in Invitation.objects.filter(role=""):
        email = (invitation.email or "").strip().lower()
        if email and not email.endswith(school_domain):
            invitation.role = "company"
        else:
            invitation.role = "student"
            if not invitation.revoked_at:
                invitation.revoked_at = now
            invitation.accepted = False
        invitation.save(update_fields=["role", "revoked_at", "accepted"])


class Migration(migrations.Migration):
    dependencies = [
        ("users", "0017_rolechangelog"),
    ]

    operations = [
        migrations.RunPython(fix_invitation_roles, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="invitation",
            name="role",
            field=models.CharField(choices=[("student", "Student"), ("director", "Director"), ("company", "Company")], max_length=20),
        ),
    ]
