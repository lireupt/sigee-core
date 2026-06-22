from django.db import migrations


def backfill_company_course_scopes(apps, schema_editor):
    CompanyCourse = apps.get_model("users", "CompanyCourse")
    CompanyCourseScope = apps.get_model("users", "CompanyCourseScope")
    SchoolYear = apps.get_model("users", "SchoolYear")
    Internship = apps.get_model("internships", "Internship")
    InternshipOffer = apps.get_model("internships", "InternshipOffer")

    active_school_year = SchoolYear.objects.filter(status="active").order_by("-starts_on").first()

    # Safe initial rule:
    # 1. Backfill the active school year from existing CompanyCourse rows.
    # 2. Only infer historical year-aware scope from actual operational records.
    if active_school_year:
        for link in CompanyCourse.objects.all().iterator():
            CompanyCourseScope.objects.get_or_create(
                company_id=link.company_id,
                course_id=link.course_id,
                school_year_id=active_school_year.id,
                defaults={
                    "is_active": link.is_active,
                    "notes": link.notes,
                },
            )

    historical_pairs = set()

    internship_pairs = Internship.objects.exclude(
        school_year_id__isnull=True,
        course_id__isnull=True,
    ).values_list("company_id", "course_id", "school_year_id")
    for company_id, course_id, school_year_id in internship_pairs.iterator():
        historical_pairs.add((company_id, course_id, school_year_id))

    offer_pairs = InternshipOffer.objects.exclude(
        school_year_id__isnull=True,
        course_id__isnull=True,
    ).values_list("company_id", "course_id", "school_year_id")
    for company_id, course_id, school_year_id in offer_pairs.iterator():
        historical_pairs.add((company_id, course_id, school_year_id))

    for company_id, course_id, school_year_id in historical_pairs:
        CompanyCourseScope.objects.get_or_create(
            company_id=company_id,
            course_id=course_id,
            school_year_id=school_year_id,
            defaults={"is_active": True, "notes": ""},
        )


class Migration(migrations.Migration):

    dependencies = [
        ("internships", "0019_assignment_company_evaluation"),
        ("users", "0053_companycoursescope"),
    ]

    operations = [
        migrations.RunPython(backfill_company_course_scopes, migrations.RunPython.noop),
    ]
