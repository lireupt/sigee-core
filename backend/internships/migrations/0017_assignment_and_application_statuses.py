from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("internships", "0016_candidateapplication"),
    ]

    operations = [
        migrations.AlterField(
            model_name="candidateapplication",
            name="status",
            field=models.CharField(
                choices=[
                    ("applied", "Applied"),
                    ("shortlisted", "Shortlisted"),
                    ("rejected", "Rejected"),
                    ("withdrawn", "Withdrawn"),
                ],
                default="applied",
                max_length=20,
            ),
        ),
        migrations.AlterField(
            model_name="internshipassignment",
            name="status",
            field=models.CharField(
                choices=[
                    ("proposed", "Proposed"),
                    ("accepted", "Accepted"),
                    ("completed", "Completed"),
                    ("declined", "Declined"),
                    ("cancelled", "Cancelled"),
                ],
                default="proposed",
                max_length=20,
            ),
        ),
    ]
