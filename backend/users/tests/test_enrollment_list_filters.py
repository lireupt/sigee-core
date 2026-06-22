from datetime import date

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from users.models import (
    Course,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    User,
)


def _link_super_director_to_course(super_director, school_year, course):
    group = OperationalGroup.objects.create(name="Grupo filtros", is_active=True)
    OperationalGroupMembership.objects.create(
        group=group,
        user=super_director,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    OperationalGroupCourse.objects.create(group=group, course=course)
    return group


@pytest.mark.django_db
def test_enrollments_support_course_status_and_search_filters_for_super_director():
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    super_director = User.objects.create_user(
        username="sup_filter",
        email="sup_filter@escola.example",
        password="pass",
        role="super_director",
    )

    course_a = Course.objects.create(name="Informatica", code="INF")
    course_b = Course.objects.create(name="Multimedia", code="MM")
    _link_super_director_to_course(super_director, school_year, course_a)
    _link_super_director_to_course(super_director, school_year, course_b)

    student_a = User.objects.create_user(
        username="student_filter_a",
        email="a30001@escola.example",
        password="pass",
        role="student",
        first_name="Alice",
    )
    student_b = User.objects.create_user(
        username="student_filter_b",
        email="a30002@escola.example",
        password="pass",
        role="student",
        first_name="Bruno",
    )
    profile_a = StudentProfile.objects.create(user=student_a, course=course_a, student_number="30001")
    profile_b = StudentProfile.objects.create(user=student_b, course=course_b, student_number="30002")

    StudentEnrollment.objects.create(
        student_profile=profile_a,
        school_year=school_year,
        course=course_a,
        status=StudentEnrollment.STATUS_ENROLLED,
    )
    StudentEnrollment.objects.create(
        student_profile=profile_b,
        school_year=school_year,
        course=course_b,
        status=StudentEnrollment.STATUS_COMPLETED,
    )

    client = APIClient()
    client.force_authenticate(super_director)

    by_course = client.get("/api/enrollments/", {"school_year": school_year.code, "course": str(course_a.id)})
    assert by_course.status_code == status.HTTP_200_OK
    assert by_course.data["count"] == 1
    assert by_course.data["results"][0]["course"] == course_a.id

    by_status = client.get(
        "/api/enrollments/",
        {"school_year": school_year.code, "status": StudentEnrollment.STATUS_COMPLETED},
    )
    assert by_status.status_code == status.HTTP_200_OK
    assert by_status.data["count"] == 1
    assert by_status.data["results"][0]["status"] == StudentEnrollment.STATUS_COMPLETED

    by_search = client.get("/api/enrollments/", {"school_year": school_year.code, "search": "Alice"})
    assert by_search.status_code == status.HTTP_200_OK
    assert by_search.data["count"] == 1
    assert by_search.data["results"][0]["student_email"] == "a30001@escola.example"
