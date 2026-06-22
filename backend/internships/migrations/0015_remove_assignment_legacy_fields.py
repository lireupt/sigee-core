from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("internships", "0014_assignment_enrollment_not_null_and_active_unique"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="internshipassignment",
            name="student",
        ),
        migrations.RemoveField(
            model_name="internshipassignment",
            name="academic_year",
        ),
    ]
