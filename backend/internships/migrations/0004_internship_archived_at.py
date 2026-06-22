from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("internships", "0003_internships_flow"),
    ]

    operations = [
        migrations.AddField(
            model_name="internship",
            name="archived_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddIndex(
            model_name="internship",
            index=models.Index(fields=["status"], name="internships_status_idx"),
        ),
        migrations.AddIndex(
            model_name="internship",
            index=models.Index(fields=["company"], name="internships_company_idx"),
        ),
        migrations.AddIndex(
            model_name="internship",
            index=models.Index(fields=["archived_at"], name="internships_archived_at_idx"),
        ),
        migrations.AddIndex(
            model_name="internship",
            index=models.Index(fields=["submitted_at"], name="internships_submitted_at_idx"),
        ),
    ]
