from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("internships", "0031_documenttemplate_assignmentdocument_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="internshipassignment",
            name="closed_early_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="internshipassignment",
            name="closed_early_reason",
            field=models.TextField(blank=True, null=True),
        ),
        migrations.AlterField(
            model_name="internshipassignment",
            name="status",
            field=models.CharField(
                choices=[
                    ("proposed", "Proposed"),
                    ("accepted", "Accepted"),
                    ("interruption_requested", "Interruption requested"),
                    ("interrupted", "Interrupted"),
                    ("closed_early", "Closed early"),
                    ("completed", "Completed"),
                    ("declined", "Declined"),
                    ("cancelled", "Cancelled"),
                ],
                default="proposed",
                max_length=32,
            ),
        ),
    ]
