from math import ceil

from django.db import migrations


def _required_hours(assignment):
    internship = getattr(assignment, "internship", None)
    enrollment = getattr(assignment, "enrollment", None)
    required_minutes = int(getattr(internship, "required_total_minutes", 0) or 0) or int(
        getattr(enrollment, "required_total_minutes", 0) or 0
    )
    if required_minutes <= 0:
        return 0
    return int(ceil(required_minutes / 60))


def backfill_daily_logs(apps, schema_editor):
    InternshipAssignment = apps.get_model("internships", "InternshipAssignment")
    InternshipDailyLog = apps.get_model("internships", "InternshipDailyLog")

    assignments = InternshipAssignment.objects.select_related(
        "internship__company",
        "enrollment__school_year",
        "enrollment__student_profile__user",
    ).filter(status__in=["accepted", "completed"])

    for assignment in assignments.iterator():
        InternshipDailyLog.objects.get_or_create(
            assignment=assignment,
            defaults={
                "student": assignment.enrollment.student_profile.user,
                "director": assignment.proposed_by,
                "company": assignment.internship.company,
                "school_year": assignment.enrollment.school_year,
                "total_required_hours": _required_hours(assignment),
                "status": "completed" if assignment.status == "completed" else "active",
            },
        )


def noop_reverse(apps, schema_editor):
    return None


class Migration(migrations.Migration):
    dependencies = [
        ("internships", "0020_internshipdailylog_internshipdailylogentry_and_more"),
    ]

    operations = [
        migrations.RunPython(backfill_daily_logs, noop_reverse),
    ]
