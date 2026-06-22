import re

from django.db import migrations
from django.utils import timezone


YEAR_RE = re.compile(r"^\s*(\d{4})\s*/\s*(\d{2,4})\s*$")


def _canonical_year_code(raw_value):
    if not raw_value:
        return None
    value = str(raw_value).strip()
    if not value:
        return None
    match = YEAR_RE.match(value)
    if not match:
        return value
    start = int(match.group(1))
    end_token = match.group(2)
    end_year = int(end_token) if len(end_token) == 4 else (start // 100) * 100 + int(end_token)
    return f"{start:04d}/{end_year:04d}"


def _year_candidates(raw_value):
    value = (raw_value or "").strip()
    if not value:
        return []
    candidates = [value]
    canonical = _canonical_year_code(value)
    if canonical and canonical not in candidates:
        candidates.append(canonical)
    match = YEAR_RE.match(canonical or "")
    if match:
        start = int(match.group(1))
        short_code = f"{start:04d}/{str(int(match.group(2)))[-2:]}"
        if short_code not in candidates:
            candidates.append(short_code)
    return candidates


def backfill_assignment_enrollment(apps, schema_editor):
    InternshipAssignment = apps.get_model("internships", "InternshipAssignment")
    CourseYearRequirement = apps.get_model("internships", "CourseYearRequirement")
    SchoolYear = apps.get_model("users", "SchoolYear")
    StudentProfile = apps.get_model("users", "StudentProfile")
    StudentEnrollment = apps.get_model("users", "StudentEnrollment")

    school_year_id_by_code = {item.code: item.id for item in SchoolYear.objects.all().only("id", "code")}
    now = timezone.now()
    unresolved = []

    assignments = InternshipAssignment.objects.filter(enrollment__isnull=True).select_related("internship")
    for assignment in assignments.iterator(chunk_size=500):
        year_id = None
        canonical_code = _canonical_year_code(getattr(assignment, "academic_year", ""))
        for candidate in _year_candidates(getattr(assignment, "academic_year", "")):
            year_id = school_year_id_by_code.get(candidate)
            if year_id:
                break
        if not year_id:
            unresolved.append(str(assignment.pk))
            continue

        student_profile = StudentProfile.objects.filter(user_id=assignment.student_id).first()
        if not student_profile:
            student_profile = StudentProfile.objects.create(user_id=assignment.student_id)

        course_id = student_profile.course_id or getattr(assignment.internship, "course_id", None)
        required_total_minutes = 0
        if course_id and canonical_code:
            req = (
                CourseYearRequirement.objects.filter(
                    course_id=course_id,
                    academic_year=canonical_code,
                    active=True,
                )
                .order_by("-updated_at")
                .first()
            )
            if req:
                required_total_minutes = int(req.required_minutes)

        enrollment, created = StudentEnrollment.objects.get_or_create(
            student_profile_id=student_profile.id,
            school_year_id=year_id,
            defaults={
                "course_id": course_id,
                "required_total_minutes": required_total_minutes,
                "status": "enrolled",
                "enrolled_at": now,
            },
        )
        dirty_fields = []
        if not created:
            if enrollment.course_id is None and course_id is not None:
                enrollment.course_id = course_id
                dirty_fields.append("course_id")
            if enrollment.required_total_minutes == 0 and required_total_minutes > 0:
                enrollment.required_total_minutes = required_total_minutes
                dirty_fields.append("required_total_minutes")
            if dirty_fields:
                enrollment.save(update_fields=dirty_fields + ["updated_at"])

        assignment.enrollment_id = enrollment.id
        assignment.save(update_fields=["enrollment"])

    if unresolved:
        print(
            "[phase3-backfill] InternshipAssignment rows without school-year mapping: "
            + ", ".join(unresolved[:100])
            + (" ..." if len(unresolved) > 100 else "")
        )


class Migration(migrations.Migration):
    dependencies = [
        ("internships", "0012_internshipassignment_enrollment"),
    ]

    operations = [
        migrations.RunPython(backfill_assignment_enrollment, migrations.RunPython.noop),
    ]
