from .scopes import apply_director_scope


class CourseScopedQuerysetMixin:
    def apply_course_scope(self, qs, user, course_field: str = "course_id", school_year=None):
        return apply_director_scope(
            qs,
            user,
            course_field,
            school_year=school_year,
            request=getattr(self, "request", None),
        )
