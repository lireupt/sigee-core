from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0091_company_course_association_request"),
    ]

    operations = [
        migrations.AddField(
            model_name="companylocation",
            name="notes",
            field=models.TextField(blank=True),
        ),
    ]
