from django.db import migrations, models
import django.db.models.deletion


def backfill_invite_target_role(apps, schema_editor):
    Invite = apps.get_model("users", "Invite")
    for invite in Invite.objects.all():
        if not invite.target_role:
            invite.target_role = "course_director" if invite.role == "director" else invite.role
            invite.save(update_fields=["target_role"])


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0036_invitation_target_role_and_staff_role"),
    ]

    operations = [
        migrations.AddField(
            model_name="invite",
            name="target_role",
            field=models.CharField(blank=True, choices=[("student", "Student"), ("course_director", "Course Director"), ("staff_technician", "Staff Technician")], max_length=20, null=True),
        ),
        migrations.CreateModel(
            name="InviteCourse",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("course", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="invite_courses", to="users.course")),
                ("invite", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="invite_courses", to="users.invite")),
            ],
        ),
        migrations.AddConstraint(
            model_name="invitecourse",
            constraint=models.UniqueConstraint(fields=("invite", "course"), name="uniq_invite_course"),
        ),
        migrations.RunPython(backfill_invite_target_role, migrations.RunPython.noop),
    ]
