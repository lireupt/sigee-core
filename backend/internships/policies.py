from rest_framework.exceptions import PermissionDenied

from core import policies as policy


class CourseScopedQuerysetMixin:
    def apply_course_scope(self, qs, user, course_field: str, school_year=None):
        return policy.filter_queryset_by_courses(
            qs,
            user,
            course_field,
            school_year=school_year,
            request=getattr(self, "request", None),
        )


def require_student_in_scope(student, user, school_year=None):
    policy.require_student_in_scope(
        student,
        user,
        school_year=school_year,
    )
