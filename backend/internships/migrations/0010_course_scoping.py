from django.db import migrations, models
import django.db.models.deletion


def _ensure_fallback_course(apps):
    Course = apps.get_model("users", "Course")
    fallback = Course.objects.filter(code="TBD").first()
    if not fallback:
        fallback = Course.objects.create(name="Curso por definir", code="TBD", active=False)
    return fallback


def _infer_course_for_internship(internship, apps, fallback):
    StudentProfile = apps.get_model("users", "StudentProfile")
    course_ids = list(
        StudentProfile.objects.filter(
            user__internship_assignments__internship=internship,
            course__isnull=False,
        )
        .values_list("course_id", flat=True)
        .distinct()
    )
    if len(course_ids) == 1:
        return course_ids[0], False
    if course_ids:
        return course_ids[0], True
    return fallback.id, True


def _infer_course_for_offer(offer, company_course_map, fallback):
    course_ids = company_course_map.get(offer.company_id) or []
    if len(course_ids) == 1:
        return course_ids[0], False
    return fallback.id, True


def backfill_courses(apps, schema_editor):
    Internship = apps.get_model("internships", "Internship")
    InternshipOffer = apps.get_model("internships", "InternshipOffer")
    CompanyCourse = apps.get_model("users", "CompanyCourse")

    fallback = _ensure_fallback_course(apps)

    for internship in Internship.objects.all().iterator():
        course_id, review_required = _infer_course_for_internship(internship, apps, fallback)
        Internship.objects.filter(pk=internship.pk).update(
            course_id=course_id,
            course_review_required=review_required,
        )

    # Create company-course links based on internships
    for internship in Internship.objects.exclude(course_id__isnull=True).iterator():
        CompanyCourse.objects.get_or_create(
            company_id=internship.company_id,
            course_id=internship.course_id,
            defaults={"is_active": True},
        )

    company_courses = CompanyCourse.objects.filter(is_active=True).values("company_id", "course_id")
    company_course_map = {}
    for entry in company_courses:
        company_course_map.setdefault(entry["company_id"], []).append(entry["course_id"])

    for offer in InternshipOffer.objects.all().iterator():
        course_id, review_required = _infer_course_for_offer(offer, company_course_map, fallback)
        InternshipOffer.objects.filter(pk=offer.pk).update(
            course_id=course_id,
            course_review_required=review_required,
        )


def reverse_backfill(apps, schema_editor):
    # Keep data as-is on reverse; schema changes are handled by migration rollback.
    return


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0034_company_director_course_models"),
        ("internships", "0009_academic_year_requirements"),
    ]

    operations = [
        migrations.AddField(
            model_name="internshipoffer",
            name="course",
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name="internship_offers", to="users.course"),
        ),
        migrations.AddField(
            model_name="internshipoffer",
            name="course_review_required",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="internship",
            name="course",
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name="internships", to="users.course"),
        ),
        migrations.AddField(
            model_name="internship",
            name="course_review_required",
            field=models.BooleanField(default=False),
        ),
        migrations.RunPython(backfill_courses, reverse_backfill),
        migrations.AlterField(
            model_name="internshipoffer",
            name="course",
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="internship_offers", to="users.course"),
        ),
        migrations.AlterField(
            model_name="internship",
            name="course",
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="internships", to="users.course"),
        ),
    ]
