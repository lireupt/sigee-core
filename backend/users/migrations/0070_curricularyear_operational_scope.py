from django.db import migrations, models


def _label_for(value):
    return f"{value}.º ano"


def seed_curricular_years(apps, schema_editor):
    CurricularYear = apps.get_model("users", "CurricularYear")
    StudentEnrollment = apps.get_model("users", "StudentEnrollment")

    supported_values = {1, 2, 3}
    values = set(supported_values)
    values.update(
        value
        for value in StudentEnrollment.objects.exclude(curricular_year__isnull=True)
        .values_list("curricular_year", flat=True)
        if value
    )

    for value in sorted(values):
        CurricularYear.objects.update_or_create(
            value=value,
            defaults={
                "label": _label_for(value),
                "is_active": value in supported_values,
                "ordering": value,
            },
        )


def unseed_curricular_years(apps, schema_editor):
    CurricularYear = apps.get_model("users", "CurricularYear")
    CurricularYear.objects.filter(value__in=[1, 2, 3]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0069_alter_companyprofile_logo"),
    ]

    operations = [
        migrations.CreateModel(
            name="CurricularYear",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("value", models.PositiveIntegerField(unique=True)),
                ("label", models.CharField(max_length=50)),
                ("is_active", models.BooleanField(default=True)),
                ("ordering", models.PositiveIntegerField(default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "ordering": ["ordering", "value"],
            },
        ),
        migrations.AddIndex(
            model_name="curricularyear",
            index=models.Index(fields=["is_active", "ordering"], name="users_curri_is_acti_aff086_idx"),
        ),
        migrations.AddIndex(
            model_name="curricularyear",
            index=models.Index(fields=["value"], name="users_curri_value_75c0e4_idx"),
        ),
        migrations.AddField(
            model_name="operationalgroupcourse",
            name="curricular_years",
            field=models.ManyToManyField(
                blank=True,
                help_text="Anos de escolaridade abrangidos para este curso. Vazio significa todos os anos de escolaridade.",
                related_name="operational_group_courses",
                to="users.curricularyear",
            ),
        ),
        migrations.RunPython(seed_curricular_years, unseed_curricular_years),
    ]
