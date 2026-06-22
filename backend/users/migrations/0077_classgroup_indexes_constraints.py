from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("users", "0076_backfill_class_groups"),
    ]

    operations = [
        migrations.AddIndex(
            model_name="operationalgroupcoursedirectorassignment",
            index=models.Index(fields=["status", "is_active"], name="users_opera_status_c9a0c3_idx"),
        ),
        migrations.AddIndex(
            model_name="operationalgroupcoursedirectorassignment",
            index=models.Index(fields=["class_group", "is_active"], name="users_opera_class_g_f97d1c_idx"),
        ),
        migrations.AddIndex(
            model_name="studentenrollment",
            index=models.Index(fields=["class_group_ref", "status"], name="users_stude_class_g_bb2e11_idx"),
        ),
        migrations.AddConstraint(
            model_name="operationalgroupcoursedirectorassignment",
            constraint=models.UniqueConstraint(
                fields=("group_course", "curricular_year", "class_group", "director"),
                name="uniq_operational_course_year_director",
            ),
        ),
        migrations.AddConstraint(
            model_name="operationalgroupcoursedirectorassignment",
            constraint=models.UniqueConstraint(
                condition=models.Q(("is_active", True), ("status", "active")),
                fields=("group_course", "curricular_year", "class_group"),
                name="uniq_active_director_per_class_group",
            ),
        ),
        migrations.AddIndex(
            model_name="classgroup",
            index=models.Index(fields=["school_year", "course", "curricular_year"], name="users_class_school__a21d08_idx"),
        ),
        migrations.AddIndex(
            model_name="classgroup",
            index=models.Index(fields=["course", "curricular_year", "is_active"], name="users_class_course__e1e31c_idx"),
        ),
        migrations.AddConstraint(
            model_name="classgroup",
            constraint=models.UniqueConstraint(
                fields=("school_year", "course", "curricular_year", "code"),
                name="uniq_class_group_year_course_curricular_code",
            ),
        ),
    ]
