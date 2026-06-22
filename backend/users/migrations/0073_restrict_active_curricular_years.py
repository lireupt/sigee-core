from django.db import migrations


SUPPORTED_CURRICULAR_YEARS = {1, 2, 3}


def restrict_active_curricular_years(apps, schema_editor):
    CurricularYear = apps.get_model("users", "CurricularYear")
    for value in sorted(SUPPORTED_CURRICULAR_YEARS):
        CurricularYear.objects.update_or_create(
            value=value,
            defaults={
                "label": f"{value}.º ano",
                "is_active": True,
                "ordering": value,
            },
        )
    CurricularYear.objects.exclude(value__in=SUPPORTED_CURRICULAR_YEARS).update(is_active=False)


def noop(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0072_operationalgroupcoursedirectorassignment"),
    ]

    operations = [
        migrations.RunPython(restrict_active_curricular_years, noop),
    ]
