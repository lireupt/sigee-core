import pytest
from rest_framework import status
from rest_framework.test import APIClient

from users.models import (
    Course,
    DirectorProfile,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
    User,
)


@pytest.mark.django_db
def test_director_cannot_access_super_director_endpoints():
    director = User.objects.create_user(username="dir", email="dir@escola.example", role="director", password="pass")
    director_profile = DirectorProfile.objects.create(user=director)

    client = APIClient()
    client.force_authenticate(director)

    resp_list = client.get("/api/directors/")
    assert resp_list.status_code == status.HTTP_403_FORBIDDEN

    resp_courses = client.get(f"/api/directors/{director_profile.id}/courses/")
    assert resp_courses.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_super_director_can_access_super_director_endpoints():
    school_year = SchoolYear.objects.create(
        code="2026/2027",
        starts_on="2026-09-01",
        ends_on="2027-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    super_director = User.objects.create_user(
        username="sup", email="sup@escola.example", role="super_director", password="pass"
    )
    director = User.objects.create_user(username="dir2", email="dir2@escola.example", role="director", password="pass")
    director_profile = DirectorProfile.objects.create(user=director)
    course = Course.objects.create(name="TIS", code="TIS")
    group = OperationalGroup.objects.create(name="Grupo TIS", is_active=True)
    OperationalGroupMembership.objects.create(
        group=group,
        user=super_director,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    OperationalGroupMembership.objects.create(
        group=group,
        user=director,
        role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
    )
    OperationalGroupCourse.objects.create(group=group, course=course)

    client = APIClient()
    client.force_authenticate(super_director)

    resp_list = client.get("/api/directors/")
    assert resp_list.status_code == status.HTTP_200_OK

    resp_courses = client.get(f"/api/directors/{director_profile.id}/courses/")
    assert resp_courses.status_code == status.HTTP_200_OK


@pytest.mark.django_db
def test_platform_admin_forbidden_from_super_director_endpoints():
    platform_admin = User.objects.create_user(
        username="pa1", email="pa1@escola.example", role="platform_admin", password="pass"
    )
    director = User.objects.create_user(username="dir_pa", email="dir_pa@escola.example", role="director", password="pass")
    director_profile = DirectorProfile.objects.create(user=director)
    Course.objects.create(name="GPSI", code="GPSI")

    client = APIClient()
    client.force_authenticate(platform_admin)

    resp_list = client.get("/api/directors/")
    assert resp_list.status_code == status.HTTP_403_FORBIDDEN

    resp_courses = client.get(f"/api/directors/{director_profile.id}/courses/")
    assert resp_courses.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_platform_admin_forbidden_from_director_operational_endpoints():
    platform_admin = User.objects.create_user(
        username="pa_ops", email="pa_ops@escola.example", role="platform_admin", password="pass"
    )
    client = APIClient()
    client.force_authenticate(platform_admin)

    response = client.get("/api/companies/")
    assert response.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_system_admin_can_access_super_endpoints_even_with_company_role():
    SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-07-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    admin = User.objects.create_superuser(
        username="admin", email="admin@escola.example", password="pass"
    )
    admin.role = "company"
    admin.save(update_fields=["role"])
    director = User.objects.create_user(username="dir3", email="dir3@escola.example", role="director", password="pass")
    director_profile = DirectorProfile.objects.create(user=director)

    client = APIClient()
    client.force_authenticate(admin)

    resp_list = client.get("/api/directors/")
    assert resp_list.status_code == status.HTTP_200_OK

    resp_courses = client.get(f"/api/directors/{director_profile.id}/courses/")
    assert resp_courses.status_code == status.HTTP_200_OK
