from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


def backfill_target_role(apps, schema_editor):
    Invitation = apps.get_model("users", "Invitation")
    for invitation in Invitation.objects.all().iterator():
        if not getattr(invitation, "target_role", ""):
            role = invitation.role or ""
            if role == "director":
                invitation.target_role = "course_director"
            else:
                invitation.target_role = role
            invitation.save(update_fields=["target_role"])


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0035_rename_users_compa_company_1b331b_idx_users_compa_company_85e2a6_idx_and_more"),
    ]

    operations = [
        migrations.AlterField(
            model_name="user",
            name="role",
            field=models.CharField(
                choices=[
                    ("student", "Student"),
                    ("director", "Course Director"),
                    ("super_director", "Super Director"),
                    ("company", "Company"),
                    ("staff_technician", "Staff/Technician"),
                ],
                default="company",
                max_length=20,
            ),
        ),
        migrations.AlterField(
            model_name="invitation",
            name="role",
            field=models.CharField(
                choices=[
                    ("student", "Student"),
                    ("director", "Director"),
                    ("super_director", "Super Director"),
                    ("company", "Company"),
                    ("staff_technician", "Staff/Technician"),
                ],
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name="invitation",
            name="target_role",
            field=models.CharField(
                blank=True,
                choices=[
                    ("student", "Student"),
                    ("course_director", "Course Director"),
                    ("super_director", "Super Director"),
                    ("company", "Company"),
                    ("staff_technician", "Staff/Technician"),
                ],
                default="",
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name="invitation",
            name="created_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="invitations_created",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.RunPython(backfill_target_role, migrations.RunPython.noop),
    ]

