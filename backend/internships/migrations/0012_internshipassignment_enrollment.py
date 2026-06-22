from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("users", "0040_studentenrollment"),
        ("internships", "0011_timesheet_audit_fields"),
    ]

    operations = [
        migrations.AddField(
            model_name="internshipassignment",
            name="enrollment",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="assignments",
                to="users.studentenrollment",
            ),
        ),
    ]
