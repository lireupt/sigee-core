from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("internships", "0018_internship_school_year"),
    ]

    operations = [
        migrations.AddField(
            model_name="internshipassignment",
            name="company_classification",
            field=models.PositiveSmallIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="internshipassignment",
            name="company_completion_confirmed",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="internshipassignment",
            name="company_evaluated_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="internshipassignment",
            name="company_evaluated_by",
            field=models.ForeignKey(
                blank=True,
                limit_choices_to={"role": "company"},
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="internship_assignments_company_evaluated",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="internshipassignment",
            name="company_evaluation_comment",
            field=models.TextField(blank=True, null=True),
        ),
    ]
