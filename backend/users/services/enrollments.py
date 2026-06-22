import logging
import re
from typing import Optional

from django.db import transaction
from rest_framework.exceptions import ValidationError

from users.models import SchoolYear, StudentEnrollment, StudentProfile
from users.utils.school_years import resolve_school_year


_YEAR_RE = re.compile(r"^\s*(\d{4})\s*/\s*(\d{2,4})\s*$")
logger = logging.getLogger(__name__)


def normalize_school_year_code(raw_value: str | None) -> Optional[str]:
    if not raw_value:
        return None
    value = str(raw_value).strip()
    if not value:
        return None
    match = _YEAR_RE.match(value)
    if not match:
        return value
    start = int(match.group(1))
    end_token = match.group(2)
    end_year = int(end_token) if len(end_token) == 4 else (start // 100) * 100 + int(end_token)
    return f"{start:04d}/{end_year:04d}"


def _resolve_required_total_minutes(course_id: int | None, school_year_code: str | None) -> int:
    if not course_id or not school_year_code:
        return 0
    from internships.models import CourseYearRequirement

    req = (
        CourseYearRequirement.objects.filter(course_id=course_id, academic_year=school_year_code, active=True)
        .order_by("-updated_at")
        .first()
    )
    return int(req.required_minutes) if req else 0


def _get_or_create_school_year_from_code(school_year_code: str):
    normalized_code = normalize_school_year_code(school_year_code) or school_year_code
    try:
        return resolve_school_year(value=normalized_code)
    except ValidationError:
        match = _YEAR_RE.match(normalized_code or "")
        if not match:
            raise
        start = int(match.group(1))
        end = int(match.group(2)) if len(match.group(2)) == 4 else (start // 100) * 100 + int(match.group(2))
        code = f"{start:04d}/{end:04d}"
        school_year, _ = SchoolYear.objects.get_or_create(
            code=code,
            defaults={
                "starts_on": f"{start:04d}-09-01",
                "ends_on": f"{end:04d}-08-31",
                "status": SchoolYear.STATUS_PLANNED,
            },
        )
        return school_year


def resolve_student_academic_context(student_profile, school_year):
    # StudentEnrollment is the canonical academic layer per school year.
    # Legacy StudentProfile fields remain as compatibility fallback only.
    school_year_obj = school_year
    if isinstance(school_year, str):
        normalized_code = normalize_school_year_code(school_year) or school_year
        school_year_obj = SchoolYear.objects.filter(code=normalized_code).first()

    enrollment = None
    if student_profile and school_year_obj is not None:
        enrollment = (
            StudentEnrollment.objects.select_related("course", "school_year")
            .filter(student_profile=student_profile, school_year=school_year_obj)
            .first()
        )

    if enrollment:
        return {
            "course": enrollment.course,
            "class_group": enrollment.class_group or "",
            "curricular_year": enrollment.curricular_year,
        }

    return {
        "course": getattr(student_profile, "course", None),
        "class_group": getattr(student_profile, "class_group", "") or "",
        "curricular_year": getattr(student_profile, "ano", None),
    }


def student_profile_in_course_scope(student_profile, course_ids, school_year=None) -> bool:
    if not student_profile or not course_ids:
        return False

    if school_year is not None:
        normalized_year = normalize_school_year_code(getattr(school_year, "code", school_year)) or str(school_year)
        context = resolve_student_academic_context(student_profile, school_year)
        course = context.get("course")
        if StudentEnrollment.objects.filter(student_profile=student_profile, school_year__code=normalized_year).exists():
            return bool(course and course.id in course_ids)

        profile_year = normalize_school_year_code(getattr(student_profile, "school_year", None))
        if profile_year and profile_year == normalized_year:
            logger.warning(
                "student_scope_profile_fallback_used",
                extra={
                    "student_profile_id": getattr(student_profile, "id", None),
                    "school_year": normalized_year,
                    "course_id": getattr(course, "id", None),
                },
            )
            return bool(course and course.id in course_ids)
        return False

    if StudentEnrollment.objects.filter(student_profile=student_profile, course_id__in=course_ids).exists():
        return True
    return bool(getattr(student_profile, "course_id", None) in course_ids)


@transaction.atomic
def backfill_missing_enrollment_from_profile(student_profile, school_year=None):
    if not student_profile:
        return None, False

    target_year = school_year or getattr(student_profile, "school_year", "")
    normalized_code = normalize_school_year_code(getattr(target_year, "code", target_year)) if target_year else None
    if not normalized_code:
        return None, False

    school_year_obj = target_year if hasattr(target_year, "id") else _get_or_create_school_year_from_code(normalized_code)
    if school_year_obj is None:
        return None, False

    course = getattr(student_profile, "course", None)
    class_group = getattr(student_profile, "class_group", "") or ""
    curricular_year = getattr(student_profile, "ano", None)
    if not course and not class_group and curricular_year is None:
        return None, False

    required_total = _resolve_required_total_minutes(getattr(course, "id", None), school_year_obj.code)
    enrollment, created = StudentEnrollment.objects.get_or_create(
        student_profile=student_profile,
        school_year=school_year_obj,
        defaults={
            "course": course,
            "class_group": class_group,
            "curricular_year": curricular_year,
            "required_total_minutes": required_total,
            "status": StudentEnrollment.STATUS_ENROLLED,
        },
    )
    dirty_fields = []
    if not created:
        if enrollment.course_id is None and getattr(course, "id", None):
            enrollment.course = course
            dirty_fields.append("course")
        if not enrollment.class_group and class_group:
            enrollment.class_group = class_group
            dirty_fields.append("class_group")
        if enrollment.curricular_year is None and curricular_year is not None:
            enrollment.curricular_year = curricular_year
            dirty_fields.append("curricular_year")
        if enrollment.required_total_minutes == 0 and required_total > 0:
            enrollment.required_total_minutes = required_total
            dirty_fields.append("required_total_minutes")
        if dirty_fields:
            enrollment.save(update_fields=dirty_fields + ["updated_at"])
    return enrollment, created


@transaction.atomic
def get_or_create_enrollment_for_student_year(student_user, school_year_code: str, default_course=None):
    normalized_code = normalize_school_year_code(school_year_code) or school_year_code
    school_year = _get_or_create_school_year_from_code(normalized_code)
    profile, _ = StudentProfile.objects.get_or_create(user=student_user)
    academic_context = resolve_student_academic_context(profile, school_year)
    course_id = getattr(academic_context.get("course"), "id", None) or getattr(default_course, "id", None)
    required_total = _resolve_required_total_minutes(course_id, school_year.code)

    enrollment, created = StudentEnrollment.objects.get_or_create(
        student_profile=profile,
        school_year=school_year,
        defaults={
            "course_id": course_id,
            "required_total_minutes": required_total,
            "status": StudentEnrollment.STATUS_ENROLLED,
        },
    )
    dirty_fields = []
    if not created:
        if enrollment.course_id is None and course_id is not None:
            enrollment.course_id = course_id
            dirty_fields.append("course_id")
        if enrollment.required_total_minutes == 0 and required_total > 0:
            enrollment.required_total_minutes = required_total
            dirty_fields.append("required_total_minutes")
        if dirty_fields:
            enrollment.save(update_fields=dirty_fields + ["updated_at"])
    return enrollment
