from django.db import migrations, models


def backfill_school_responsibilities(apps, schema_editor):
    User = apps.get_model("users", "User")
    DirectorProfile = apps.get_model("users", "DirectorProfile")
    DirectorCourse = apps.get_model("users", "DirectorCourse")
    OperationalGroupMembership = apps.get_model("users", "OperationalGroupMembership")
    SchoolResponsibility = apps.get_model("users", "SchoolResponsibility")

    for user in User.objects.filter(role="director").iterator():
        SchoolResponsibility.objects.update_or_create(
            user_id=user.id,
            responsibility="director",
            defaults={"is_active": True},
        )

    for user in User.objects.filter(role="super_director").iterator():
        SchoolResponsibility.objects.update_or_create(
            user_id=user.id,
            responsibility="super_director",
            defaults={"is_active": True},
        )

        has_director_profile = DirectorProfile.objects.filter(user_id=user.id).exists()
        has_active_director_course = DirectorCourse.objects.filter(director__user_id=user.id, is_active=True).exists()
        has_director_group_membership = OperationalGroupMembership.objects.filter(
            user_id=user.id,
            role_in_group="director",
        ).exists()

        if has_director_profile or has_active_director_course or has_director_group_membership:
            SchoolResponsibility.objects.update_or_create(
                user_id=user.id,
                responsibility="director",
                defaults={"is_active": True},
            )


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0058_rename_users_compa_company_f43e33_idx_users_compa_company_2e3e40_idx_and_more"),
    ]

    operations = [
        migrations.CreateModel(
            name="SchoolResponsibility",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("responsibility", models.CharField(choices=[("director", "Course Director"), ("super_director", "Super Director")], max_length=32)),
                ("is_active", models.BooleanField(default=True)),
                ("metadata", models.JSONField(blank=True, default=dict)),
                ("granted_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("user", models.ForeignKey(on_delete=models.deletion.CASCADE, related_name="school_responsibilities", to="users.user")),
            ],
            options={
                "indexes": [
                    models.Index(fields=["responsibility", "is_active"], name="users_schoo_respons_6786b8_idx"),
                    models.Index(fields=["user", "is_active"], name="users_schoo_user_id_a7b275_idx"),
                ],
                "constraints": [
                    models.UniqueConstraint(fields=("user", "responsibility"), name="uniq_school_responsibility_user_code"),
                ],
            },
        ),
        migrations.RunPython(backfill_school_responsibilities, migrations.RunPython.noop),
    ]
