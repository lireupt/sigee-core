from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0038_user_picture"),
    ]

    operations = [
        migrations.CreateModel(
            name="SchoolYear",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code", models.CharField(max_length=20, unique=True)),
                ("starts_on", models.DateField()),
                ("ends_on", models.DateField()),
                (
                    "status",
                    models.CharField(
                        choices=[("planned", "Planned"), ("active", "Active"), ("closed", "Closed")],
                        default="planned",
                        max_length=20,
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "ordering": ["-starts_on"],
                "indexes": [
                    models.Index(fields=["status"], name="users_schoo_status_21215d_idx"),
                    models.Index(fields=["starts_on", "ends_on"], name="users_schoo_starts__8f8a43_idx"),
                ],
                "constraints": [
                    models.UniqueConstraint(
                        condition=models.Q(status="active"),
                        fields=("status",),
                        name="uniq_active_school_year",
                    )
                ],
            },
        ),
        migrations.AddField(
            model_name="directorcourse",
            name="school_year",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="director_courses",
                to="users.schoolyear",
            ),
        ),
        migrations.CreateModel(
            name="TechnicianCourse",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "course",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="technician_courses",
                        to="users.course",
                    ),
                ),
                (
                    "school_year",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="technician_courses",
                        to="users.schoolyear",
                    ),
                ),
                (
                    "technician",
                    models.ForeignKey(
                        limit_choices_to={"role": "staff_technician"},
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="technician_courses",
                        to="users.user",
                    ),
                ),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(
                        fields=("technician", "course", "school_year"),
                        name="uniq_technician_course_year",
                    )
                ],
                "indexes": [
                    models.Index(fields=["technician", "course"], name="users_techn_technic_5aa6ac_idx"),
                    models.Index(fields=["school_year", "is_active"], name="users_techn_school__614ec9_idx"),
                ],
            },
        ),
        migrations.RemoveConstraint(
            model_name="directorcourse",
            name="uniq_director_course",
        ),
        migrations.AddConstraint(
            model_name="directorcourse",
            constraint=models.UniqueConstraint(
                fields=("director", "course", "school_year"),
                name="uniq_director_course_year",
            ),
        ),
        migrations.AddIndex(
            model_name="directorcourse",
            index=models.Index(fields=["school_year", "is_active"], name="users_direc_school__93024d_idx"),
        ),
    ]
