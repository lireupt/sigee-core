from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from users.models import (
    ClassGroup,
    Course,
    CurricularYear,
    SchoolYear,
    Turma,
    User,
)


def _curricular_year(value):
    obj, _ = CurricularYear.objects.update_or_create(
        value=value,
        defaults={"label": f"{value}.º ano", "ordering": value, "is_active": True},
    )
    return obj


def _school_year(code, *, starts, ends, status_value=SchoolYear.STATUS_PLANNED):
    obj, _ = SchoolYear.objects.get_or_create(
        code=code,
        defaults={"starts_on": starts, "ends_on": ends, "status": status_value},
    )
    return obj


class PlacementPreparationApiTest(APITestCase):
    def setUp(self):
        self.url = reverse("super-director-placement-preparation")
        self.super_director = User.objects.create_user(
            username="sd_prep",
            email="sd_prep@escola.example",
            password="pass",
            role="super_director",
        )
        self.course = Course.objects.create(name="Informática", code="INF", final_curricular_year=3)
        _curricular_year(1)
        _curricular_year(2)
        _curricular_year(3)
        self.source_year = _school_year(
            "2024/2025", starts="2024-09-01", ends="2025-07-31", status_value=SchoolYear.STATUS_ACTIVE
        )
        self.target_year = _school_year(
            "2025/2026", starts="2025-09-01", ends="2026-07-31"
        )

    def test_preview_suggests_next_curricular_year_for_each_active_placement(self):
        # Two different base turmas: one in year 1, one in year 2.
        turma_a = Turma.objects.create(course=self.course, code="A")
        turma_b = Turma.objects.create(course=self.course, code="B")
        ClassGroup.objects.create(school_year=self.source_year, course=self.course, turma=turma_a, curricular_year=1)
        ClassGroup.objects.create(school_year=self.source_year, course=self.course, turma=turma_b, curricular_year=2)
        self.client.force_authenticate(user=self.super_director)
        resp = self.client.get(self.url, {
            "source_school_year": self.source_year.code,
            "target_school_year": self.target_year.code,
        })
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        suggestions = {item["turma_code"]: item for item in resp.data["suggestions"]}
        self.assertEqual(suggestions["A"]["suggested_curricular_year"], 2)
        self.assertEqual(suggestions["A"]["suggested_code"], "11A")
        self.assertEqual(suggestions["B"]["suggested_curricular_year"], 3)
        self.assertEqual(suggestions["B"]["suggested_code"], "12B")

    def test_preview_marks_terminal_placements(self):
        turma = Turma.objects.create(course=self.course, code="A")
        ClassGroup.objects.create(school_year=self.source_year, course=self.course, turma=turma, curricular_year=3)
        self.client.force_authenticate(user=self.super_director)
        resp = self.client.get(self.url, {
            "source_school_year": self.source_year.code,
            "target_school_year": self.target_year.code,
        })
        item = resp.data["suggestions"][0]
        self.assertTrue(item["terminal"])
        self.assertIsNone(item["suggested_curricular_year"])

    def test_preview_marks_existing_target_placement(self):
        turma = Turma.objects.create(course=self.course, code="A")
        ClassGroup.objects.create(school_year=self.source_year, course=self.course, turma=turma, curricular_year=1)
        ClassGroup.objects.create(
            school_year=self.target_year, course=self.course, turma=turma, curricular_year=2
        )
        self.client.force_authenticate(user=self.super_director)
        resp = self.client.get(self.url, {
            "source_school_year": self.source_year.code,
            "target_school_year": self.target_year.code,
        })
        item = resp.data["suggestions"][0]
        self.assertIsNotNone(item["existing_target_placement_id"])
        self.assertEqual(resp.data["actionable_count"], 0)

    def test_confirm_creates_placement_for_accepted_suggestions(self):
        turma = Turma.objects.create(course=self.course, code="A")
        ClassGroup.objects.create(school_year=self.source_year, course=self.course, turma=turma, curricular_year=1)
        self.client.force_authenticate(user=self.super_director)
        resp = self.client.post(self.url, {
            "target_school_year": self.target_year.code,
            "placements": [{
                "turma_id": turma.id,
                "course_id": self.course.id,
                "curricular_year": 2,
            }],
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        self.assertEqual(resp.data["created_count"], 1)
        self.assertTrue(
            ClassGroup.objects.filter(school_year=self.target_year, turma=turma, curricular_year=2).exists()
        )

    def test_confirm_split_scenario_creates_two_placements_from_one_source(self):
        # Source 1INF has many students; school splits it into year-2 INFA and
        # INFB (two brand new base turmas with clean identities).
        source_turma = Turma.objects.create(course=self.course, code="INF")
        ClassGroup.objects.create(school_year=self.source_year, course=self.course, turma=source_turma, curricular_year=1)
        turma_a = Turma.objects.create(course=self.course, code="INFA", label="INF A")
        turma_b = Turma.objects.create(course=self.course, code="INFB", label="INF B")
        self.client.force_authenticate(user=self.super_director)
        resp = self.client.post(self.url, {
            "target_school_year": self.target_year.code,
            "placements": [
                {"turma_id": turma_a.id, "curricular_year": 2},
                {"turma_id": turma_b.id, "curricular_year": 2},
            ],
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        self.assertEqual(resp.data["created_count"], 2)
        codes = sorted(
            ClassGroup.objects.filter(school_year=self.target_year, course=self.course).values_list("code", flat=True)
        )
        self.assertEqual(codes, ["11INFA", "11INFB"])

    def test_confirm_merge_scenario_creates_one_placement_from_two_sources(self):
        # Two sources (INFA + INFB) collapse into a single new base (INF).
        turma_a = Turma.objects.create(course=self.course, code="INFA")
        turma_b = Turma.objects.create(course=self.course, code="INFB")
        ClassGroup.objects.create(school_year=self.source_year, course=self.course, turma=turma_a, curricular_year=1)
        ClassGroup.objects.create(school_year=self.source_year, course=self.course, turma=turma_b, curricular_year=1)
        merged = Turma.objects.create(course=self.course, code="INF", label="INF")
        self.client.force_authenticate(user=self.super_director)
        resp = self.client.post(self.url, {
            "target_school_year": self.target_year.code,
            "placements": [
                {"turma_id": merged.id, "curricular_year": 2},
            ],
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        self.assertEqual(resp.data["created_count"], 1)
        self.assertEqual(
            list(ClassGroup.objects.filter(school_year=self.target_year, course=self.course).values_list("code", flat=True)),
            ["11INF"],
        )

    def test_confirm_skips_existing_target_placement(self):
        turma = Turma.objects.create(course=self.course, code="A")
        ClassGroup.objects.create(school_year=self.source_year, course=self.course, turma=turma, curricular_year=1)
        ClassGroup.objects.create(
            school_year=self.target_year, course=self.course, turma=turma, curricular_year=2
        )
        self.client.force_authenticate(user=self.super_director)
        resp = self.client.post(self.url, {
            "target_school_year": self.target_year.code,
            "placements": [{"turma_id": turma.id, "curricular_year": 2}],
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        self.assertEqual(resp.data["created_count"], 0)
        self.assertEqual(resp.data["skipped_count"], 1)

    def test_director_cannot_access_preview(self):
        director = User.objects.create_user(
            username="reg_dir2", email="d2@escola.example", password="pass", role="director"
        )
        self.client.force_authenticate(user=director)
        resp = self.client.get(self.url, {
            "source_school_year": self.source_year.code,
            "target_school_year": self.target_year.code,
        })
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_preview_rejects_same_source_and_target(self):
        self.client.force_authenticate(user=self.super_director)
        resp = self.client.get(self.url, {
            "source_school_year": self.source_year.code,
            "target_school_year": self.source_year.code,
        })
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
