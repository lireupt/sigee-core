from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0033_merge_0032_course_index_and_student_number"),
    ]

    operations = [
        migrations.CreateModel(
            name="InvitationCourse",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "course",
                    models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="invitation_courses", to="users.course"),
                ),
                (
                    "invitation",
                    models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="invitation_courses", to="users.invitation"),
                ),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(fields=("invitation", "course"), name="uniq_invitation_course"),
                ],
            },
        ),
        migrations.CreateModel(
            name="CompanyCourse",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("is_active", models.BooleanField(default=True)),
                ("notes", models.TextField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "company",
                    models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="company_courses", to="users.companyprofile"),
                ),
                (
                    "course",
                    models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="company_courses", to="users.course"),
                ),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(fields=("company", "course"), name="uniq_company_course"),
                ],
            },
        ),
        migrations.CreateModel(
            name="DirectorCourse",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "course",
                    models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="director_courses", to="users.course"),
                ),
                (
                    "director",
                    models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="director_courses", to="users.directorprofile"),
                ),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(fields=("director", "course"), name="uniq_director_course"),
                ],
            },
        ),
        migrations.AddField(
            model_name="companyprofile",
            name="courses",
            field=models.ManyToManyField(blank=True, related_name="companies", through="users.CompanyCourse", to="users.course"),
        ),
        migrations.AddField(
            model_name="directorprofile",
            name="courses",
            field=models.ManyToManyField(blank=True, related_name="directors", through="users.DirectorCourse", to="users.course"),
        ),
        migrations.AddIndex(
            model_name="companycourse",
            index=models.Index(fields=["company", "course"], name="users_compa_company_1b331b_idx"),
        ),
        migrations.AddIndex(
            model_name="companycourse",
            index=models.Index(fields=["course", "is_active"], name="users_compa_course_9dd5f8_idx"),
        ),
        migrations.AddIndex(
            model_name="directorcourse",
            index=models.Index(fields=["director", "course"], name="users_direc_directo_3f80f8_idx"),
        ),
        migrations.AddIndex(
            model_name="directorcourse",
            index=models.Index(fields=["course", "is_active"], name="users_direc_course_3d6077_idx"),
        ),
    ]

