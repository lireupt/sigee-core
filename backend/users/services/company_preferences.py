from users.models import Course


def normalize_requested_course_ids(raw_value):
    if raw_value in (None, ""):
        return []
    if not isinstance(raw_value, list):
        raise ValueError("requested_course_ids must be a list")

    normalized = []
    seen = set()
    for item in raw_value:
        try:
            course_id = int(item)
        except (TypeError, ValueError):
            raise ValueError("requested_course_ids contains an invalid course id") from None
        if course_id in seen:
            continue
        seen.add(course_id)
        normalized.append(course_id)
    return normalized


def validate_requested_course_ids(course_ids):
    if not course_ids:
        return []
    found_ids = set(Course.objects.filter(id__in=course_ids, active=True).values_list("id", flat=True))
    missing = [course_id for course_id in course_ids if course_id not in found_ids]
    if missing:
        raise ValueError("requested_course_ids contains unavailable courses")
    return course_ids


def serialize_requested_courses(course_ids):
    if not course_ids:
        return []
    courses = Course.objects.filter(id__in=course_ids).order_by("name")
    return [
        {
            "id": course.id,
            "name": course.name,
            "code": course.code,
            "active": course.active,
        }
        for course in courses
    ]
