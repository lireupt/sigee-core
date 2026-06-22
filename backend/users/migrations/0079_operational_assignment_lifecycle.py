from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0078_director_profile_lifecycle"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="operationalgroupcoursedirectorassignment",
            name="changed_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="operationalgroupcoursedirectorassignment",
            name="changed_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="changed_operational_director_assignments",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="operationalgroupcoursedirectorassignment",
            name="effective_from",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="operationalgroupcoursedirectorassignment",
            name="requires_director_replacement",
            field=models.BooleanField(default=False),
        ),
        migrations.AlterField(
            model_name="operationalgroupcoursedirectorassignment",
            name="status",
            field=models.CharField(
                choices=[
                    ("active", "Ativo"),
                    ("temporarily_suspended", "Suspenso temporariamente"),
                    ("replaced", "Substituído"),
                    ("ended", "Terminado"),
                ],
                default="active",
                max_length=32,
            ),
        ),
    ]
