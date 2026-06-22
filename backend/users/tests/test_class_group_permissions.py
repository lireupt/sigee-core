from unittest.mock import patch

from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from users.models import (
    ClassGroup,
    Course,
    CurricularYear,
    DirectorCourse,
    DirectorProfile,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupCourseDirectorAssignment,
    OperationalGroupMembership,
    SchoolYear,
    User,
)


def _ensure_curricular_year(value=2):
    year, _ = CurricularYear.objects.update_or_create(
        value=value,
        defaults={"label": f"{value}.º ano", "ordering": value, "is_active": True},
    )
    return year


def _ensure_school_year(code="2025/2026", status_value=SchoolYear.STATUS_ACTIVE):
    obj, _ = SchoolYear.objects.get_or_create(
        code=code,
        defaults={
            "starts_on": "2025-09-01",
            "ends_on": "2026-07-31",
            "status": status_value,
        },
    )
    return obj


def _make_class_group(course, school_year, *, curricular_year=2, code="A", is_active=True):
    return ClassGroup.objects.create(
        school_year=school_year,
        course=course,
        curricular_year=curricular_year,
        code=code,
        label=f"{curricular_year}.º {code}",
        is_active=is_active,
    )


def _make_super_director_group(super_director, course, school_year):
    group = OperationalGroup.objects.create(
        name=f"Grupo {course.code}-{school_year.code}",
        is_active=True,
    )
    OperationalGroupMembership.objects.create(
        group=group,
        user=super_director,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    OperationalGroupCourse.objects.create(group=group, course=course)
    return group


def _assign_director_to_class_group(group, course, director, *, curricular_year=2, class_group=None):
    year = _ensure_curricular_year(curricular_year)
    link, _ = OperationalGroupCourse.objects.get_or_create(group=group, course=course)
    link.curricular_years.add(year)
    OperationalGroupMembership.objects.get_or_create(
        group=group,
        user=director,
        role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
    )
    return OperationalGroupCourseDirectorAssignment.objects.create(
        group_course=link,
        curricular_year=year,
        class_group=class_group,
        director=director,
        status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
        is_active=True,
    )


class ClassGroupPermissionsTest(APITestCase):
    def setUp(self):
        self.list_url = reverse("class-groups")
        self.school_year = _ensure_school_year()
        _ensure_curricular_year(2)
        self.course = Course.objects.create(name="Engenharia", code="ENG")

        self.super_director = User.objects.create_user(
            username="cg_super",
            email="cg_super@escola.example",
            password="pass",
            role="super_director",
        )
        self.group = _make_super_director_group(self.super_director, self.course, self.school_year)

        self.director = User.objects.create_user(
            username="cg_dir",
            email="cg_dir@escola.example",
            password="pass",
            role="director",
        )
        DirectorProfile.objects.create(user=self.director)
        DirectorCourse.objects.create(
            director=self.director.director_profile, course=self.course, is_active=True
        )

        self.assigned_class_group = _make_class_group(
            self.course, self.school_year, code="A"
        )
        self.inactive_class_group = _make_class_group(
            self.course, self.school_year, code="B", is_active=False
        )
        self.other_class_group = _make_class_group(
            self.course, self.school_year, code="C"
        )

        _assign_director_to_class_group(
            self.group,
            self.course,
            self.director,
            curricular_year=2,
            class_group=self.assigned_class_group,
        )

    def _detail_url(self, class_group_id):
        return reverse("class-groups-detail", args=[class_group_id])

    # Super Director write permissions
    def test_super_director_can_create_class_group(self):
        self.client.force_authenticate(user=self.super_director)
        payload = {
            "school_year": self.school_year.id,
            "course": self.course.id,
            "curricular_year": 2,
            "code": "D",
            "is_active": True,
        }
        resp = self.client.post(self.list_url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        self.assertTrue(
            ClassGroup.objects.filter(course=self.course, turma__code="D").exists()
        )

    def test_super_director_update_ignores_derived_label_and_keeps_lifecycle_editable(self):
        # ``code`` and ``label`` are derived from the permanent Turma and are
        # therefore read-only on the API surface; lifecycle fields like
        # ``is_active`` remain editable.
        self.client.force_authenticate(user=self.super_director)
        url = self._detail_url(self.assigned_class_group.id)
        original_label = self.assigned_class_group.label
        resp = self.client.patch(
            url,
            {"label": "Atualizada", "is_active": False},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        self.assigned_class_group.refresh_from_db()
        self.assertEqual(self.assigned_class_group.label, original_label)
        self.assertFalse(self.assigned_class_group.is_active)

    def test_super_director_can_deactivate_class_group(self):
        self.client.force_authenticate(user=self.super_director)
        url = self._detail_url(self.assigned_class_group.id)
        resp = self.client.patch(url, {"is_active": False}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        self.assigned_class_group.refresh_from_db()
        self.assertFalse(self.assigned_class_group.is_active)

    def test_super_director_can_reactivate_class_group(self):
        self.client.force_authenticate(user=self.super_director)
        url = self._detail_url(self.inactive_class_group.id)
        resp = self.client.patch(url, {"is_active": True}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        self.inactive_class_group.refresh_from_db()
        self.assertTrue(self.inactive_class_group.is_active)

    def test_super_director_can_list_active_and_inactive_class_groups(self):
        self.client.force_authenticate(user=self.super_director)
        resp = self.client.get(self.list_url, {"course_id": self.course.id})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        turma_codes = {item["turma_code"] for item in resp.data["results"]}
        self.assertEqual(turma_codes, {"A", "B", "C"})

    # Director write blocks
    def test_director_cannot_create_class_group(self):
        self.client.force_authenticate(user=self.director)
        payload = {
            "school_year": self.school_year.id,
            "course": self.course.id,
            "curricular_year": 2,
            "code": "Z",
            "is_active": True,
        }
        resp = self.client.post(self.list_url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(
            ClassGroup.objects.filter(course=self.course, turma__code="Z").exists()
        )

    def test_director_cannot_update_class_group(self):
        self.client.force_authenticate(user=self.director)
        url = self._detail_url(self.assigned_class_group.id)
        original_active = self.assigned_class_group.is_active
        resp = self.client.patch(url, {"is_active": not original_active}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)
        self.assigned_class_group.refresh_from_db()
        self.assertEqual(self.assigned_class_group.is_active, original_active)

    def test_director_cannot_deactivate_class_group(self):
        self.client.force_authenticate(user=self.director)
        url = self._detail_url(self.assigned_class_group.id)
        resp = self.client.patch(url, {"is_active": False}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)
        self.assigned_class_group.refresh_from_db()
        self.assertTrue(self.assigned_class_group.is_active)

    def test_director_cannot_reactivate_class_group(self):
        self.client.force_authenticate(user=self.director)
        url = self._detail_url(self.inactive_class_group.id)
        resp = self.client.patch(url, {"is_active": True}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)
        self.inactive_class_group.refresh_from_db()
        self.assertFalse(self.inactive_class_group.is_active)

    def test_director_cannot_put_replace_class_group(self):
        self.client.force_authenticate(user=self.director)
        url = self._detail_url(self.assigned_class_group.id)
        payload = {
            "school_year": self.school_year.id,
            "course": self.course.id,
            "curricular_year": 2,
            "code": "A",
            "label": "Hijack",
            "is_active": True,
        }
        resp = self.client.put(url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    # Director read scope
    def test_director_list_only_returns_assigned_active_class_groups(self):
        self.client.force_authenticate(user=self.director)
        resp = self.client.get(self.list_url, {"course_id": self.course.id})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        turma_codes = {item["turma_code"] for item in resp.data["results"]}
        self.assertEqual(turma_codes, {"A"})

    def test_director_does_not_see_other_directors_class_groups(self):
        other_director = User.objects.create_user(
            username="other_dir",
            email="other_dir@escola.example",
            password="pass",
            role="director",
        )
        DirectorProfile.objects.create(user=other_director)
        DirectorCourse.objects.create(
            director=other_director.director_profile, course=self.course, is_active=True
        )
        _assign_director_to_class_group(
            self.group,
            self.course,
            other_director,
            curricular_year=2,
            class_group=self.other_class_group,
        )

        self.client.force_authenticate(user=self.director)
        resp = self.client.get(self.list_url, {"course_id": self.course.id})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        turma_codes = {item["turma_code"] for item in resp.data["results"]}
        self.assertEqual(turma_codes, {"A"})

    def test_director_cannot_force_active_zero_to_see_inactive_groups(self):
        self.client.force_authenticate(user=self.director)
        # Even when querying for inactive, Director should never see them.
        resp = self.client.get(self.list_url, {"course_id": self.course.id, "active": "0"})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["count"], 0)

    def test_director_cannot_retrieve_class_group_detail(self):
        self.client.force_authenticate(user=self.director)
        url = self._detail_url(self.assigned_class_group.id)
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    # Unauthenticated
    def test_unauthenticated_cannot_list_class_groups(self):
        resp = self.client.get(self.list_url)
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_unauthenticated_cannot_create_class_group(self):
        resp = self.client.post(self.list_url, {}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)


class DirectorInviteClassGroupTest(APITestCase):
    """Director invite/import flows must reject arbitrary class_group text."""

    def setUp(self):
        self.invites_url = reverse("invites-create")
        self.school_year = _ensure_school_year()
        _ensure_curricular_year(2)
        self.course = Course.objects.create(name="Multimedia", code="MM")
        self.director = User.objects.create_user(
            username="invdir",
            email="invdir@escola.example",
            password="pass",
            role="director",
        )
        DirectorProfile.objects.create(user=self.director)
        self.class_group = _make_class_group(self.course, self.school_year, code="A")
        self.group = OperationalGroup.objects.create(
            name=f"Grupo {self.course.code} invites",
            is_active=True,
        )
        OperationalGroupCourse.objects.create(group=self.group, course=self.course)
        _assign_director_to_class_group(
            self.group,
            self.course,
            self.director,
            curricular_year=2,
            class_group=self.class_group,
        )

    @patch("users.invite_views.send_student_invite_email")
    def test_director_invite_rejects_arbitrary_class_group_text(self, _send):
        self.client.force_authenticate(user=self.director)
        payload = {
            "process_number": "55555",
            "role": "student",
            "meta": {
                "course_id": str(self.course.id),
                "class_group": "FREE-TEXT",
                "school_year": self.school_year.code,
                "curricular_year": 2,
            },
        }
        resp = self.client.post(self.invites_url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("class_group", resp.data)

    @patch("users.invite_views.send_student_invite_email")
    def test_director_invite_requires_class_group_id(self, _send):
        self.client.force_authenticate(user=self.director)
        payload = {
            "process_number": "55556",
            "role": "student",
            "meta": {
                "course_id": str(self.course.id),
                "school_year": self.school_year.code,
                "curricular_year": 2,
            },
        }
        resp = self.client.post(self.invites_url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("class_group_id", resp.data)

    @patch("users.invite_views.send_student_invite_email")
    def test_director_invite_succeeds_with_valid_class_group_id(self, _send):
        self.client.force_authenticate(user=self.director)
        payload = {
            "process_number": "55557",
            "role": "student",
            "meta": {
                "course_id": str(self.course.id),
                "class_group_id": self.class_group.id,
                "school_year": self.school_year.code,
                "curricular_year": 2,
                "nif": "123456789",
            },
        }
        resp = self.client.post(self.invites_url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)

    @patch("users.invite_views.send_student_invite_email")
    def test_director_invite_rejects_inactive_class_group(self, _send):
        inactive = _make_class_group(self.course, self.school_year, code="X", is_active=False)
        self.client.force_authenticate(user=self.director)
        payload = {
            "process_number": "55558",
            "role": "student",
            "meta": {
                "course_id": str(self.course.id),
                "class_group_id": inactive.id,
                "school_year": self.school_year.code,
                "curricular_year": 2,
            },
        }
        resp = self.client.post(self.invites_url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("class_group_id", resp.data)
