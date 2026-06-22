from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0079_operational_assignment_lifecycle"),
    ]

    operations = [
        migrations.AddField(
            model_name="operationalgroupcoursedirectorassignment",
            name="end_note",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="operationalgroupcoursedirectorassignment",
            name="end_reason",
            field=models.CharField(blank=True, max_length=100),
        ),
    ]
