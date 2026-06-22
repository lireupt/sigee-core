# users/tests/test_user_api.py
from datetime import date

from rest_framework.test import APITestCase
from users.models import (
    Course,
    DirectorCourse,
    DirectorProfile,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
    User,
)
from users.services.school_responsibilities import backfill_school_responsibilities
from django.urls import reverse


class UserSocialLoginTest(APITestCase):
    def test_user_role_student(self):
        # Simula criação manual (já que flow Google real requer mocks)
        u = User.objects.create_user(username="aluno", email="aluno.teste@gmail.com", role="student")
        self.assertEqual(u.role, "student")

    def test_user_role_director(self):
        u = User.objects.create_user(username="diretor", email="diretor.teste@gmail.com", role="director")
        self.assertEqual(u.role, "director")

    def test_jwt_login(self):
        User.objects.create_user(
            username="empresa_test",
            email="empresa_test@example.com",
            password="Str0ng!Pass",
            role="company",
        )
        resp = self.client.post("/api/auth/business/login/", {
            "email": "empresa_test@example.com",
            "password": "Str0ng!Pass",
        })
        self.assertEqual(resp.status_code, 200)
        self.assertIn("access", resp.data)

    def test_me_returns_actual_role_even_for_superuser(self):
        admin = User.objects.create_superuser(username="admin", email="admin@escola.example", password="pass")
        admin.role = "company"
        admin.first_name = "Ana"
        admin.last_name = "Silva"
        admin.picture = "https://example.com/avatar.png"
        admin.save(update_fields=["role", "first_name", "last_name", "picture"])
        self.client.force_authenticate(user=admin)
        resp = self.client.get("/api/me/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data.get("effective_role"), "company")
        self.assertEqual(resp.data.get("role"), "company")
        self.assertTrue(resp.data.get("is_superuser"))
        self.assertEqual(resp.data.get("first_name"), "Ana")
        self.assertEqual(resp.data.get("last_name"), "Silva")
        self.assertEqual(resp.data.get("picture"), "https://example.com/avatar.png")
        self.assertEqual(resp.data.get("identity_type"), "company")
        self.assertEqual(resp.data.get("available_responsibilities"), [])
        self.assertEqual(resp.data.get("allowed_contexts"), [])
        self.assertIsNone(resp.data.get("active_context"))
        self.assertIsNone(resp.data.get("context_scope_summary"))

    def test_me_adds_dual_responsibility_identity_metadata_without_breaking_legacy_fields(self):
        year = SchoolYear.objects.create(
            code="2025/2026",
            starts_on=date(2025, 9, 1),
            ends_on=date(2026, 7, 31),
            status=SchoolYear.STATUS_ACTIVE,
        )
        user = User.objects.create_user(
            username="supdual",
            email="supdual@escola.example",
            password="pass",
            role="super_director",
            first_name="Joana",
            last_name="Silva",
        )
        course = Course.objects.create(name="Turismo", code="TUR")
        director_profile = DirectorProfile.objects.create(user=user)
        DirectorCourse.objects.create(director=director_profile, course=course, school_year=year, is_active=True)
        group = OperationalGroup.objects.create(name="Grupo Turismo", is_active=True)
        OperationalGroupMembership.objects.create(
            group=group,
            user=user,
            role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
        )
        OperationalGroupCourse.objects.create(group=group, course=course)
        backfill_school_responsibilities(User.objects.filter(pk=user.pk))

        self.client.force_authenticate(user=user)
        resp = self.client.get("/api/me/")

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data.get("role"), "super_director")
        self.assertEqual(resp.data.get("effective_role"), "super_director")
        self.assertEqual(resp.data.get("identity_type"), "school_staff")
        self.assertEqual(resp.data.get("first_name"), "Joana")
        self.assertEqual(resp.data.get("last_name"), "Silva")

        responsibilities = resp.data.get("available_responsibilities")
        self.assertEqual(
            responsibilities,
            [
                {"code": "director", "label": "Diretor de Curso", "has_scope": True},
                {"code": "super_director", "label": "Super Diretor", "has_scope": True},
            ],
        )
        self.assertEqual(
            resp.data.get("allowed_contexts"),
            [
                {"code": "director", "label": "Diretor de Curso", "default_route": "/director/dashboard"},
                {"code": "super_director", "label": "Super Diretor", "default_route": "/super-director/dashboard"},
            ],
        )
        self.assertIsNone(resp.data.get("preferred_staff_context"))
        self.assertEqual(
            resp.data.get("active_context"),
            {"code": "super_director", "label": "Super Diretor", "source": "legacy_role"},
        )
        self.assertEqual(
            resp.data.get("context_scope_summary"),
            {
                "school_year": year.code,
                "course_ids": [course.id],
                "course_scopes": [{"course_id": course.id, "curricular_years": []}],
                "group_ids": [group.id],
                "has_scope": True,
            },
        )

    def test_me_returns_school_staff_identity_for_legacy_director_even_without_backfill_rows(self):
        year = SchoolYear.objects.create(
            code="2026/2027",
            starts_on=date(2026, 9, 1),
            ends_on=date(2027, 7, 31),
            status=SchoolYear.STATUS_ACTIVE,
        )
        user = User.objects.create_user(
            username="legacydir",
            email="legacydir@escola.example",
            password="pass",
            role="director",
        )
        course = Course.objects.create(name="GPSI", code="GPSI")
        director_profile = DirectorProfile.objects.create(user=user)
        DirectorCourse.objects.create(director=director_profile, course=course, school_year=year, is_active=True)

        self.client.force_authenticate(user=user)
        resp = self.client.get("/api/me/")

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data.get("identity_type"), "school_staff")
        self.assertEqual(
            resp.data.get("available_responsibilities"),
            [{"code": "director", "label": "Diretor de Curso", "has_scope": True}],
        )
        self.assertEqual(
            resp.data.get("allowed_contexts"),
            [{"code": "director", "label": "Diretor de Curso", "default_route": "/director/dashboard"}],
        )
        self.assertIsNone(resp.data.get("preferred_staff_context"))
        self.assertEqual(
            resp.data.get("active_context"),
            {"code": "director", "label": "Diretor de Curso", "source": "legacy_role"},
        )
        self.assertEqual(resp.data.get("context_scope_summary")["course_ids"], [course.id])

    def test_me_maps_legacy_course_director_role_to_director_context(self):
        year = SchoolYear.objects.create(
            code="2027/2028",
            starts_on=date(2027, 9, 1),
            ends_on=date(2028, 7, 31),
            status=SchoolYear.STATUS_ACTIVE,
        )
        user = User.objects.create_user(
            username="legacycoursedir",
            email="legacycoursedir@escola.example",
            password="pass",
            role="course_director",
        )
        course = Course.objects.create(name="TIS", code="TISCD")
        director_profile = DirectorProfile.objects.create(user=user)
        DirectorCourse.objects.create(director=director_profile, course=course, school_year=year, is_active=True)

        self.client.force_authenticate(user=user)
        resp = self.client.get("/api/me/")

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(
            resp.data.get("available_responsibilities"),
            [{"code": "director", "label": "Diretor de Curso", "has_scope": True}],
        )
        self.assertEqual(
            resp.data.get("allowed_contexts"),
            [{"code": "director", "label": "Diretor de Curso", "default_route": "/director/dashboard"}],
        )
        self.assertIsNone(resp.data.get("preferred_staff_context"))
        self.assertEqual(
            resp.data.get("active_context"),
            {"code": "director", "label": "Diretor de Curso", "source": "legacy_role"},
        )

    def test_me_uses_valid_preferred_staff_context_when_available(self):
        year = SchoolYear.objects.create(
            code="2028/2029",
            starts_on=date(2028, 9, 1),
            ends_on=date(2029, 7, 31),
            status=SchoolYear.STATUS_ACTIVE,
        )
        user = User.objects.create_user(
            username="prefdir",
            email="prefdir@escola.example",
            password="pass",
            role="super_director",
            preferred_staff_context="director",
        )
        course = Course.objects.create(name="TGPSI", code="TGPSI")
        director_profile = DirectorProfile.objects.create(user=user)
        DirectorCourse.objects.create(director=director_profile, course=course, school_year=year, is_active=True)
        group = OperationalGroup.objects.create(name="Grupo TGPSI", is_active=True)
        OperationalGroupMembership.objects.create(
            group=group,
            user=user,
            role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
        )
        OperationalGroupCourse.objects.create(group=group, course=course)
        backfill_school_responsibilities(User.objects.filter(pk=user.pk))

        self.client.force_authenticate(user=user)
        resp = self.client.get("/api/me/")

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data.get("preferred_staff_context"), "director")
        self.assertEqual(
            resp.data.get("active_context"),
            {"code": "director", "label": "Diretor de Curso", "source": "preferred_staff_context"},
        )

    def test_me_ignores_invalid_preferred_staff_context_and_falls_back_safely(self):
        year = SchoolYear.objects.create(
            code="2029/2030",
            starts_on=date(2029, 9, 1),
            ends_on=date(2030, 7, 31),
            status=SchoolYear.STATUS_ACTIVE,
        )
        user = User.objects.create_user(
            username="stalepref",
            email="stalepref@escola.example",
            password="pass",
            role="super_director",
            preferred_staff_context="director",
        )
        course = Course.objects.create(name="TMEC", code="TMEC")
        group = OperationalGroup.objects.create(name="Grupo TMEC", is_active=True)
        OperationalGroupMembership.objects.create(
            group=group,
            user=user,
            role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
        )
        OperationalGroupCourse.objects.create(group=group, course=course)
        backfill_school_responsibilities(User.objects.filter(pk=user.pk))
        user.school_responsibilities.filter(responsibility="director").delete()

        self.client.force_authenticate(user=user)
        resp = self.client.get("/api/me/")

        self.assertEqual(resp.status_code, 200)
        self.assertIsNone(resp.data.get("preferred_staff_context"))
        self.assertEqual(
            resp.data.get("active_context"),
            {"code": "super_director", "label": "Super Diretor", "source": "legacy_role"},
        )

    def test_preferred_staff_context_endpoint_updates_valid_context(self):
        year = SchoolYear.objects.create(
            code="2030/2031",
            starts_on=date(2030, 9, 1),
            ends_on=date(2031, 7, 31),
            status=SchoolYear.STATUS_ACTIVE,
        )
        user = User.objects.create_user(
            username="switcher",
            email="switcher@escola.example",
            password="pass",
            role="super_director",
        )
        course = Course.objects.create(name="Turismo", code="TUR2")
        director_profile = DirectorProfile.objects.create(user=user)
        DirectorCourse.objects.create(director=director_profile, course=course, school_year=year, is_active=True)
        group = OperationalGroup.objects.create(name="Grupo Turismo 2", is_active=True)
        OperationalGroupMembership.objects.create(
            group=group,
            user=user,
            role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
        )
        OperationalGroupCourse.objects.create(group=group, course=course)
        backfill_school_responsibilities(User.objects.filter(pk=user.pk))

        self.client.force_authenticate(user=user)
        resp = self.client.post(
            "/api/me/context-preference/",
            {"preferred_staff_context": "director"},
            format="json",
        )

        self.assertEqual(resp.status_code, 200)
        user.refresh_from_db()
        self.assertEqual(user.preferred_staff_context, "director")
        self.assertEqual(resp.data.get("preferred_staff_context"), "director")
        self.assertEqual(
            resp.data.get("active_context"),
            {"code": "director", "label": "Diretor de Curso", "source": "preferred_staff_context"},
        )

    def test_preferred_staff_context_endpoint_rejects_unauthorized_context(self):
        user = User.objects.create_user(
            username="justdirector",
            email="justdirector@escola.example",
            password="pass",
            role="director",
        )

        self.client.force_authenticate(user=user)
        resp = self.client.post(
            "/api/me/context-preference/",
            {"preferred_staff_context": "super_director"},
            format="json",
        )

        self.assertEqual(resp.status_code, 400)
        user.refresh_from_db()
        self.assertIsNone(user.preferred_staff_context)
