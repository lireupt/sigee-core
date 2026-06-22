from django.db import migrations, models
import django.db.models.deletion
from django.conf import settings


def backfill_timesheet_source(apps, schema_editor):
    TimesheetEntry = apps.get_model("internships", "TimesheetEntry")
    TimesheetEntry.objects.filter(source="").update(source="student")


class Migration(migrations.Migration):

    dependencies = [
        ("internships", "0010_course_scoping"),
    ]

    operations = [
        migrations.AddField(
            model_name="timesheetentry",
            name="source",
            field=models.CharField(choices=[("student", "Student"), ("super_director_override", "Super Director Override")], default="student", max_length=40),
        ),
        migrations.AddField(
            model_name="timesheetentry",
            name="override_note",
            field=models.CharField(blank=True, max_length=255, null=True),
        ),
        migrations.AddField(
            model_name="timesheetentry",
            name="override_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="timesheetentry",
            name="created_by",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="timesheets_created", to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name="timesheetentry",
            name="updated_by",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="timesheets_updated", to=settings.AUTH_USER_MODEL),
        ),
        migrations.RunPython(backfill_timesheet_source, migrations.RunPython.noop),
    ]
