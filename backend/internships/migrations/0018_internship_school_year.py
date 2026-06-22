from django.db import migrations, models
import django.db.models.deletion


def _infer_school_year_id_by_created_at(apps, model_name):
    Model = apps.get_model("internships", model_name)
    SchoolYear = apps.get_model("users", "SchoolYear")

    school_years = list(SchoolYear.objects.all().only("id", "code", "starts_on", "ends_on"))

    def match_year(value):
        if value is None:
            return None
        if hasattr(value, "date"):
            value = value.date()
        for school_year in school_years:
            if school_year.starts_on <= value <= school_year.ends_on:
                return school_year.id
        month = value.month
        year = value.year
        code = f"{year}/{year + 1}" if month >= 9 else f"{year - 1}/{year}"
        for school_year in school_years:
            if school_year.code == code:
                return school_year.id
        return None

    for row in Model.objects.filter(school_year__isnull=True).only("id", "created_at").iterator():
        school_year_id = match_year(row.created_at)
        if school_year_id:
            Model.objects.filter(pk=row.pk, school_year__isnull=True).update(school_year_id=school_year_id)


def backfill_offer_school_year(apps, schema_editor):
    _infer_school_year_id_by_created_at(apps, "InternshipOffer")


def backfill_internship_school_year(apps, schema_editor):
    _infer_school_year_id_by_created_at(apps, "Internship")


class Migration(migrations.Migration):
    dependencies = [
        ("users", "0051_studentenrollment_academic_fields"),
        ("internships", "0017_assignment_and_application_statuses"),
    ]

    operations = [
        migrations.AddField(
            model_name="internshipoffer",
            name="school_year",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="internship_offers",
                to="users.schoolyear",
            ),
        ),
        migrations.AddField(
            model_name="internship",
            name="school_year",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="internships",
                to="users.schoolyear",
            ),
        ),
        migrations.RunPython(backfill_offer_school_year, migrations.RunPython.noop),
        migrations.RunPython(backfill_internship_school_year, migrations.RunPython.noop),
        migrations.AddIndex(
            model_name="internshipoffer",
            index=models.Index(fields=["course", "school_year"], name="internships_course__ed9791_idx"),
        ),
        migrations.AddIndex(
            model_name="internshipoffer",
            index=models.Index(fields=["school_year", "status"], name="internships_school__5ab026_idx"),
        ),
        migrations.AddIndex(
            model_name="internship",
            index=models.Index(fields=["course", "school_year"], name="internships_course__c59f53_idx"),
        ),
        migrations.AddIndex(
            model_name="internship",
            index=models.Index(fields=["school_year", "status"], name="internships_school__317c2c_idx"),
        ),
    ]
