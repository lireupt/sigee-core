from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0031_course_model"),
    ]

    operations = [
        migrations.AddField(
            model_name="studentprofile",
            name="student_number",
            field=models.CharField(blank=True, max_length=20),
        ),
    ]
