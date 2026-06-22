import pytest
from rest_framework import status
from rest_framework.test import APIClient

from users.models import User, Course
from users.seed_data.default_courses import DEFAULT_COURSES


@pytest.mark.django_db
def test_courses_crud_permissions():
    director = User.objects.create_user(username="dir", email="dir@example.com", role="director", password="pass")
    student = User.objects.create_user(username="stud", email="stud@example.com", role="student", password="pass")

    client = APIClient()

    client.force_authenticate(user=student)
    resp_forbidden = client.post("/api/courses/", {"name": "Engenharia", "code": "ENG"}, format="json")
    assert resp_forbidden.status_code == status.HTTP_403_FORBIDDEN

    client.force_authenticate(user=director)
    create_resp = client.post("/api/courses/", {"name": "Engenharia", "code": "ENG"}, format="json")
    assert create_resp.status_code == status.HTTP_201_CREATED
    course_id = create_resp.data["id"]

    list_resp = client.get("/api/courses/")
    assert list_resp.status_code == status.HTTP_200_OK
    names = {row["name"] for row in list_resp.data["results"]}
    assert "Engenharia" in names

    update_resp = client.patch(f"/api/courses/{course_id}/", {"active": False}, format="json")
    assert update_resp.status_code == status.HTTP_200_OK
    assert update_resp.data["active"] is False

    delete_resp = client.delete(f"/api/courses/{course_id}/")
    assert delete_resp.status_code == status.HTTP_204_NO_CONTENT
    assert not Course.objects.filter(name="Engenharia").exists()
    assert Course.objects.exclude(name="Curso por definir").count() >= len(DEFAULT_COURSES)
