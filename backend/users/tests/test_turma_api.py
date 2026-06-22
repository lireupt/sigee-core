from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from internships.models import Internship, InternshipAssignment
from users.models import (
    ClassGroup,
    CompanyProfile,
    Course,
    CurricularYear,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupCourseDirectorAssignment,
    OperationalGroupMembership,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    Turma,
    User,
)


def _ensure_curricular_year(value=2):
    obj, _ = CurricularYear.objects.update_or_create(
        value=value,
        defaults={"label": f"{value}.º ano", "ordering": value, "is_active": True},
    )
    return obj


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


def _make_student_enrollment(class_group, *, status_value=StudentEnrollment.STATUS_ENROLLED):
    student = User.objects.create_user(
        username=f"student_{class_group.code}_{status_value}",
        email=f"student_{class_group.id}_{status_value}@example.com",
        password="pass",
        role="student",
    )
    profile = StudentProfile.objects.create(
        user=student,
        course=class_group.course,
        curso=class_group.course.name,
        class_group=class_group.code,
    )
    return StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=class_group.school_year,
        course=class_group.course,
        class_group=class_group.code,
        class_group_ref=class_group,
        curricular_year=class_group.curricular_year,
        status=status_value,
    )


def _make_company(course):
    company_user = User.objects.create_user(
        username=f"company_turma_{course.id}",
        email=f"company_turma_{course.id}@example.com",
        password="pass",
        role="company",
    )
    return CompanyProfile.objects.create(
        user=company_user,
        nif=f"{500000000 + course.id:09d}",
        legal_name=f"Empresa {course.code}",
        company_email=f"company_turma_{course.id}@example.com",
        contact_name="Empresa",
        contact_email=f"contact_turma_{course.id}@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )


class TurmaApiTest(APITestCase):
    def setUp(self):
        self.list_url = reverse("super-director-turmas")
        self.super_director = User.objects.create_user(
            username="sd_turma",
            email="sd_turma@escola.example",
            password="pass",
            role="super_director",
        )
        self.regular_user = User.objects.create_user(
            username="reg_user",
            email="reg@escola.example",
            password="pass",
            role="director",
        )
        self.course = Course.objects.create(name="Informática", code="INF")

    def test_super_director_can_list_turmas(self):
        Turma.objects.create(course=self.course, code="A")
        Turma.objects.create(course=self.course, code="B")
        self.client.force_authenticate(user=self.super_director)
        resp = self.client.get(self.list_url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        codes = sorted([item["code"] for item in resp.data["results"]])
        self.assertEqual(codes, ["A", "B"])

    def test_super_director_can_create_turma(self):
        self.client.force_authenticate(user=self.super_director)
        resp = self.client.post(
            self.list_url,
            {"course": self.course.id, "code": "A", "label": "Turma A"},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        self.assertTrue(Turma.objects.filter(course=self.course, code="A").exists())

    def test_super_director_create_rejects_duplicate_course_code(self):
        Turma.objects.create(course=self.course, code="A")
        self.client.force_authenticate(user=self.super_director)
        resp = self.client.post(
            self.list_url,
            {"course": self.course.id, "code": "A"},
            format="json",
        )
        self.assertIn(resp.status_code, (status.HTTP_400_BAD_REQUEST, status.HTTP_409_CONFLICT))

    def test_super_director_can_filter_by_course(self):
        other = Course.objects.create(name="Multimédia", code="MM")
        Turma.objects.create(course=self.course, code="A")
        Turma.objects.create(course=other, code="A")
        self.client.force_authenticate(user=self.super_director)
        resp = self.client.get(self.list_url, {"course_id": self.course.id})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        for item in resp.data["results"]:
            self.assertEqual(item["course"], self.course.id)

    def test_director_cannot_create_turma(self):
        self.client.force_authenticate(user=self.regular_user)
        resp = self.client.post(
            self.list_url,
            {"course": self.course.id, "code": "Z"},
            format="json",
        )
        self.assertIn(resp.status_code, (status.HTTP_403_FORBIDDEN, status.HTTP_401_UNAUTHORIZED))

    def test_unauthenticated_cannot_list_turmas(self):
        resp = self.client.get(self.list_url)
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_super_director_can_update_turma(self):
        turma = Turma.objects.create(course=self.course, code="A", label="Old")
        self.client.force_authenticate(user=self.super_director)
        url = reverse("super-director-turma-detail", args=[turma.id])
        resp = self.client.patch(url, {"label": "Nova"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        turma.refresh_from_db()
        self.assertEqual(turma.label, "Nova")

    def test_super_director_can_delete_unused_turma(self):
        turma = Turma.objects.create(course=self.course, code="DEL", label="Eliminar")
        self.client.force_authenticate(user=self.super_director)
        url = reverse("super-director-turma-detail", args=[turma.id])

        resp = self.client.delete(url)

        self.assertEqual(resp.status_code, status.HTTP_204_NO_CONTENT, resp.data if hasattr(resp, "data") else None)
        self.assertFalse(Turma.objects.filter(pk=turma.pk).exists())

    def test_super_director_cannot_delete_turma_with_history(self):
        _ensure_curricular_year(1)
        sy = _ensure_school_year("2026/2027", SchoolYear.STATUS_ACTIVE)
        class_group = ClassGroup.objects.create(
            school_year=sy,
            course=self.course,
            curricular_year=1,
            code="HIST",
            label="Histórico",
        )
        self.client.force_authenticate(user=self.super_director)
        url = reverse("super-director-turma-detail", args=[class_group.turma_id])

        resp = self.client.delete(url)

        self.assertEqual(resp.status_code, status.HTTP_409_CONFLICT)
        self.assertIn("histórico", resp.data["detail"].lower())
        self.assertTrue(Turma.objects.filter(pk=class_group.turma_id).exists())

    def test_super_director_can_deactivate_active_turma_without_active_dependencies(self):
        _ensure_curricular_year(1)
        sy = _ensure_school_year("2025/2026", SchoolYear.STATUS_ACTIVE)
        class_group = ClassGroup.objects.create(
            school_year=sy,
            course=self.course,
            curricular_year=1,
            code="FREE",
            label="Livre",
            is_active=True,
        )
        self.client.force_authenticate(user=self.super_director)
        url = reverse("super-director-turma-detail", args=[class_group.turma_id])

        resp = self.client.patch(url, {"is_active": False}, format="json")

        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        class_group.turma.refresh_from_db()
        self.assertFalse(class_group.turma.is_active)
        self.assertTrue(ClassGroup.objects.filter(pk=class_group.pk).exists())

    def test_super_director_cannot_deactivate_turma_with_active_year_students(self):
        _ensure_curricular_year(1)
        sy = _ensure_school_year("2025/2026", SchoolYear.STATUS_ACTIVE)
        class_group = ClassGroup.objects.create(
            school_year=sy,
            course=self.course,
            curricular_year=1,
            code="STUD",
            label="Com alunos",
        )
        _make_student_enrollment(class_group)
        self.client.force_authenticate(user=self.super_director)
        url = reverse("super-director-turma-detail", args=[class_group.turma_id])

        resp = self.client.patch(url, {"is_active": False}, format="json")

        self.assertEqual(resp.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(
            resp.data["detail"],
            "Não é possível desativar esta turma porque existem alunos associados no ano letivo ativo.",
        )
        class_group.turma.refresh_from_db()
        self.assertTrue(class_group.turma.is_active)

    def test_super_director_cannot_deactivate_turma_with_active_assignments(self):
        _ensure_curricular_year(1)
        sy = _ensure_school_year("2025/2026", SchoolYear.STATUS_ACTIVE)
        class_group = ClassGroup.objects.create(
            school_year=sy,
            course=self.course,
            curricular_year=1,
            code="PLAC",
            label="Com estágio",
        )
        enrollment = _make_student_enrollment(class_group, status_value=StudentEnrollment.STATUS_COMPLETED)
        company = _make_company(self.course)
        internship = Internship.objects.create(
            company=company,
            course=self.course,
            school_year=sy,
            title="Estágio",
            description="Desc",
            slots=1,
            status=Internship.STATUS_ACTIVE,
        )
        InternshipAssignment.objects.create(
            internship=internship,
            enrollment=enrollment,
            status=InternshipAssignment.STATUS_ACCEPTED,
        )
        self.client.force_authenticate(user=self.super_director)
        url = reverse("super-director-turma-detail", args=[class_group.turma_id])

        resp = self.client.patch(url, {"is_active": False}, format="json")

        self.assertEqual(resp.status_code, status.HTTP_409_CONFLICT)
        self.assertIn("estágios/colocações", resp.data["detail"])
        class_group.turma.refresh_from_db()
        self.assertTrue(class_group.turma.is_active)

    def test_super_director_cannot_deactivate_turma_with_active_director_assignment(self):
        _ensure_curricular_year(1)
        sy = _ensure_school_year("2025/2026", SchoolYear.STATUS_ACTIVE)
        class_group = ClassGroup.objects.create(
            school_year=sy,
            course=self.course,
            curricular_year=1,
            code="DIR",
            label="Com Diretor",
        )
        director = User.objects.create_user(
            username="dir_turma",
            email="dir_turma@escola.example",
            password="pass",
            role="director",
        )
        group = OperationalGroup.objects.create(name="Grupo Turma", is_active=True)
        OperationalGroupMembership.objects.create(
            group=group,
            user=self.super_director,
            role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
        )
        group_course = OperationalGroupCourse.objects.create(group=group, course=self.course)
        curricular_year = CurricularYear.objects.get(value=1)
        OperationalGroupCourseDirectorAssignment.objects.create(
            group_course=group_course,
            curricular_year=curricular_year,
            class_group=class_group,
            director=director,
            is_active=True,
            status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
        )
        self.client.force_authenticate(user=self.super_director)
        url = reverse("super-director-turma-detail", args=[class_group.turma_id])

        resp = self.client.patch(url, {"is_active": False}, format="json")

        self.assertEqual(resp.status_code, status.HTTP_409_CONFLICT)
        self.assertIn("Diretor ativo", resp.data["detail"])
        class_group.turma.refresh_from_db()
        self.assertTrue(class_group.turma.is_active)

    def test_super_director_can_deactivate_turma_with_only_old_history(self):
        _ensure_curricular_year(1)
        old_year = _ensure_school_year("2024/2025", SchoolYear.STATUS_CLOSED)
        _ensure_school_year("2025/2026", SchoolYear.STATUS_ACTIVE)
        class_group = ClassGroup.objects.create(
            school_year=old_year,
            course=self.course,
            curricular_year=1,
            code="OLD",
            label="Histórico antigo",
        )
        _make_student_enrollment(class_group)
        self.client.force_authenticate(user=self.super_director)
        url = reverse("super-director-turma-detail", args=[class_group.turma_id])

        resp = self.client.patch(url, {"is_active": False}, format="json")

        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        class_group.turma.refresh_from_db()
        self.assertFalse(class_group.turma.is_active)

    def test_turma_history_returns_chronological_occurrences(self):
        _ensure_curricular_year(1)
        _ensure_curricular_year(2)
        sy_old, _ = SchoolYear.objects.get_or_create(
            code="2024/2025",
            defaults={"starts_on": "2024-09-01", "ends_on": "2025-07-31", "status": SchoolYear.STATUS_CLOSED},
        )
        sy_new = _ensure_school_year("2025/2026", SchoolYear.STATUS_ACTIVE)
        cg_old = ClassGroup.objects.create(
            school_year=sy_old, course=self.course, curricular_year=1, code="A"
        )
        cg_new = ClassGroup.objects.create(
            school_year=sy_new, course=self.course, curricular_year=2, code="A"
        )
        # Both ClassGroups auto-resolved to the same Turma.
        self.assertEqual(cg_old.turma_id, cg_new.turma_id)
        self.client.force_authenticate(user=self.super_director)
        url = reverse("super-director-turma-history", args=[cg_old.turma_id])
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        codes = [occ["school_year_code"] for occ in resp.data["occurrences"]]
        self.assertEqual(codes, ["2024/2025", "2025/2026"])
