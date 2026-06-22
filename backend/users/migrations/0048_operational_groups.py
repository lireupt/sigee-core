from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0047_companyprofile_lookup_metadata"),
    ]

    operations = [
        migrations.CreateModel(
            name="OperationalGroup",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=255)),
                ("description", models.TextField(blank=True)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "school_year",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="operational_groups",
                        to="users.schoolyear",
                    ),
                ),
            ],
            options={
                "ordering": ["school_year__starts_on", "name"],
            },
        ),
        migrations.CreateModel(
            name="OperationalGroupCourse",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "course",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="operational_group_courses",
                        to="users.course",
                    ),
                ),
                (
                    "group",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="group_courses",
                        to="users.operationalgroup",
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="OperationalGroupMembership",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("role_in_group", models.CharField(choices=[("supervisor", "Supervisor"), ("director", "Director")], max_length=20)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "group",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="memberships",
                        to="users.operationalgroup",
                    ),
                ),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="operational_group_memberships",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
        ),
        migrations.AddIndex(
            model_name="operationalgroup",
            index=models.Index(fields=["school_year", "is_active"], name="users_opera_school__ab740a_idx"),
        ),
        migrations.AddIndex(
            model_name="operationalgroup",
            index=models.Index(fields=["is_active"], name="users_opera_is_acti_94d1f5_idx"),
        ),
        migrations.AddConstraint(
            model_name="operationalgroupcourse",
            constraint=models.UniqueConstraint(fields=("group", "course"), name="uniq_operational_group_course"),
        ),
        migrations.AddIndex(
            model_name="operationalgroupcourse",
            index=models.Index(fields=["group", "course"], name="users_opera_group_i_9f82a7_idx"),
        ),
        migrations.AddIndex(
            model_name="operationalgroupcourse",
            index=models.Index(fields=["course"], name="users_opera_course__cc65fa_idx"),
        ),
        migrations.AddConstraint(
            model_name="operationalgroupmembership",
            constraint=models.UniqueConstraint(
                fields=("group", "user", "role_in_group"),
                name="uniq_operational_group_membership_role",
            ),
        ),
        migrations.AddIndex(
            model_name="operationalgroupmembership",
            index=models.Index(fields=["user", "role_in_group"], name="users_opera_user_id_b9357e_idx"),
        ),
        migrations.AddIndex(
            model_name="operationalgroupmembership",
            index=models.Index(fields=["group", "role_in_group"], name="users_opera_group_i_4d8a56_idx"),
        ),
    ]
