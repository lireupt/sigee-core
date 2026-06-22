from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from users.models import ClassGroup, Course, CurricularYear, SchoolYear, StudentEnrollment, StudentProfile, Turma, User


def _curricular_year(value):
    return CurricularYear.objects.update_or_create(
        value=value,
        defaults={"label": f"{value}.º ano", "ordering": value, "is_active": True},
    )[0]


def _school_year(code, starts, ends, status_value=SchoolYear.STATUS_PLANNED):
    return SchoolYear.objects.create(code=code, starts_on=starts, ends_on=ends, status=status_value)


class AnnualClassGroupApiTest(APITestCase):
    def setUp(self):
        _curricular_year(1)
        _curricular_year(2)
        _curricular_year(3)
        self.super_director = User.objects.create_user(
            username="sd_annual",
            email="sd_annual@escola.example",
            password="pass",
            role="super_director",
        )
        self.director = User.objects.create_user(
            username="dir_annual",
            email="dir_annual@escola.example",
            password="pass",
            role="director",
        )
        self.course = Course.objects.create(name="Informática", code="INF", final_curricular_year=3)
        self.source_year = _school_year("2025/2026", "2025-09-01", "2026-07-31", SchoolYear.STATUS_ACTIVE)
        self.target_year = _school_year("2026/2027", "2026-09-01", "2027-07-31")

    def test_overview_counts_school_year_activity(self):
        group = ClassGroup.objects.create(school_year=self.source_year, course=self.course, curricular_year=1, code="1INF")
        student_user = User.objects.create_user(username="student1", email="s1@escola.example", password="pass", role="student")
        profile = StudentProfile.objects.create(user=student_user, student_number="1")
        StudentEnrollment.objects.create(
            student_profile=profile,
            school_year=self.source_year,
            course=self.course,
            class_group_ref=group,
            curricular_year=1,
            status=StudentEnrollment.STATUS_ENROLLED,
        )
        self.client.force_authenticate(user=self.super_director)
        resp = self.client.get(reverse("super-director-annual-class-group-school-years"))
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        row = next(item for item in resp.data["results"] if item["id"] == self.source_year.id)
        self.assertEqual(row["active_class_group_count"], 1)
        self.assertEqual(row["covered_course_count"], 1)
        self.assertEqual(row["student_count"], 1)
        self.assertEqual(row["missing_director_count"], 1)

    def test_detail_filters_only_selected_school_year(self):
        turma_a = Turma.objects.create(course=self.course, code="A")
        turma_b = Turma.objects.create(course=self.course, code="B")
        ClassGroup.objects.create(school_year=self.source_year, course=self.course, turma=turma_a, curricular_year=1)
        ClassGroup.objects.create(school_year=self.target_year, course=self.course, turma=turma_b, curricular_year=2)
        self.client.force_authenticate(user=self.super_director)
        resp = self.client.get(reverse("super-director-annual-class-group-school-year-detail", args=[self.source_year.id]))
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        self.assertEqual(resp.data["school_year"]["code"], "2025/2026")
        self.assertEqual([item["turma_code"] for item in resp.data["class_groups"]], ["A"])

    def test_preview_endpoint_suggests_progression_and_marks_finalists(self):
        turma_progress = Turma.objects.create(course=self.course, code="INF")
        turma_final = Turma.objects.create(course=self.course, code="INF-T")
        ClassGroup.objects.create(school_year=self.source_year, course=self.course, turma=turma_progress, curricular_year=1)
        ClassGroup.objects.create(school_year=self.source_year, course=self.course, turma=turma_final, curricular_year=3)
        self.client.force_authenticate(user=self.super_director)
        resp = self.client.post(
            reverse("super-director-annual-class-group-prepare-preview"),
            {"source_school_year_id": self.source_year.id, "target_school_year_id": self.target_year.id},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        suggestions = {item["turma_code"]: item for item in resp.data["suggestions"]}
        self.assertEqual(suggestions["INF"]["suggested_curricular_year"], 2)
        self.assertTrue(suggestions["INF-T"]["terminal"])

    def test_confirm_creates_only_class_groups(self):
        turma = Turma.objects.create(course=self.course, code="INF")
        ClassGroup.objects.create(school_year=self.source_year, course=self.course, turma=turma, curricular_year=1)
        before_enrollments = StudentEnrollment.objects.count()
        self.client.force_authenticate(user=self.super_director)
        resp = self.client.post(
            reverse("super-director-annual-class-group-prepare-confirm"),
            {
                "source_school_year_id": self.source_year.id,
                "target_school_year_id": self.target_year.id,
                "placements": [{"turma_id": turma.id, "curricular_year": 2}],
            },
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        self.assertEqual(
            ClassGroup.objects.filter(school_year=self.target_year, turma=turma, curricular_year=2).count(),
            1,
        )
        self.assertEqual(StudentEnrollment.objects.count(), before_enrollments)

    def test_confirm_supports_split_and_merge_manual_placements(self):
        Turma.objects.create(course=self.course, code="INFA")
        Turma.objects.create(course=self.course, code="INFB")
        merged = Turma.objects.create(course=self.course, code="INF")
        self.client.force_authenticate(user=self.super_director)
        split_resp = self.client.post(
            reverse("super-director-annual-class-group-prepare-confirm"),
            {
                "source_school_year_id": self.source_year.id,
                "target_school_year_id": self.target_year.id,
                "placements": [
                    {"turma_id": Turma.objects.get(code="INFA").id, "curricular_year": 2},
                    {"turma_id": Turma.objects.get(code="INFB").id, "curricular_year": 2},
                ],
            },
            format="json",
        )
        self.assertEqual(split_resp.status_code, status.HTTP_201_CREATED, split_resp.data)
        merge_year = _school_year("2027/2028", "2027-09-01", "2028-07-31")
        merge_resp = self.client.post(
            reverse("super-director-annual-class-group-prepare-confirm"),
            {
                "source_school_year_id": self.target_year.id,
                "target_school_year_id": merge_year.id,
                "placements": [{"turma_id": merged.id, "curricular_year": 3}],
            },
            format="json",
        )
        self.assertEqual(merge_resp.status_code, status.HTTP_201_CREATED, merge_resp.data)

    def test_confirm_skips_when_turma_already_has_placement_in_target_year(self):
        turma = Turma.objects.create(course=self.course, code="INFA")
        ClassGroup.objects.create(
            school_year=self.target_year,
            course=self.course,
            turma=turma,
            curricular_year=2,
        )
        self.client.force_authenticate(user=self.super_director)
        resp = self.client.post(
            reverse("super-director-annual-class-group-prepare-confirm"),
            {
                "source_school_year_id": self.source_year.id,
                "target_school_year_id": self.target_year.id,
                "placements": [{"turma_id": turma.id, "curricular_year": 2}],
            },
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        self.assertEqual(resp.data["created_count"], 0)
        self.assertEqual(resp.data["skipped_count"], 1)

    def test_permissions_super_director_only(self):
        self.client.force_authenticate(user=self.director)
        resp = self.client.get(reverse("super-director-annual-class-group-school-years"))
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)
