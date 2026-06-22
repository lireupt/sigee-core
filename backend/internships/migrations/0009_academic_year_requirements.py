from django.db import migrations, models
import django.db.models.deletion
from django.utils import timezone


def _infer_academic_year(date_value=None):
    if date_value is None:
        date_value = timezone.now().date()
    year = date_value.year
    if date_value.month >= 9:
        return f"{year}/{year + 1}"
    return f"{year - 1}/{year}"


def backfill_academic_years(apps, schema_editor):
    Assignment = apps.get_model("internships", "InternshipAssignment")
    Timesheet = apps.get_model("internships", "TimesheetEntry")
    Placement = apps.get_model("internships", "InternshipPlacement")

    for assignment in Assignment.objects.filter(academic_year=""):
        date_value = assignment.proposed_at.date() if assignment.proposed_at else None
        assignment.academic_year = _infer_academic_year(date_value)
        assignment.save(update_fields=["academic_year"])

    for entry in Timesheet.objects.filter(academic_year=""):
        assignment_date = entry.date or (entry.created_at.date() if entry.created_at else None)
        entry.academic_year = _infer_academic_year(assignment_date)
        entry.save(update_fields=["academic_year"])

    for placement in Placement.objects.filter(academic_year=""):
        date_value = placement.start_date or (placement.created_at.date() if placement.created_at else None)
        placement.academic_year = _infer_academic_year(date_value)
        placement.save(update_fields=["academic_year"])


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0031_course_model"),
        ("internships", "0008_fix_required_total_minutes"),
    ]

    operations = [
        migrations.AddField(
            model_name="internshipplacement",
            name="academic_year",
            field=models.CharField(blank=True, max_length=20),
        ),
        migrations.AddField(
            model_name="internshipassignment",
            name="academic_year",
            field=models.CharField(blank=True, max_length=20),
        ),
        migrations.AddField(
            model_name="timesheetentry",
            name="academic_year",
            field=models.CharField(blank=True, max_length=20),
        ),
        migrations.CreateModel(
            name="CourseYearRequirement",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("academic_year", models.CharField(max_length=20)),
                ("required_minutes", models.PositiveIntegerField(default=0)),
                ("active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "course",
                    models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="year_requirements", to="users.course"),
                ),
            ],
            options={
                "ordering": ["-academic_year"],
            },
        ),
        migrations.AddConstraint(
            model_name="courseyearrequirement",
            constraint=models.UniqueConstraint(fields=("course", "academic_year"), name="uniq_course_academic_year"),
        ),
        migrations.RunPython(backfill_academic_years, migrations.RunPython.noop),
    ]
