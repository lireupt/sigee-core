from datetime import timedelta
from unittest.mock import patch

import pytest

from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from tests.helpers.director_scope import assign_director_to_course
from users.models import (
    ClassGroup,
    Invite,
    User,
    StudentProfile,
    Course,
    CurricularYear,
    DirectorProfile,
    InviteCourse,
    Notification,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
    StudentEnrollment,
)


@pytest.fixture(autouse=True)
def escola_school_domain(monkeypatch):
    """Pin school-domain config to escola.example for this module."""
    monkeypatch.setenv("SIGEE_SCHOOL_EMAIL_DOMAIN", "escola.example")
    monkeypatch.setenv("SIGEE_STUDENT_EMAIL_TEMPLATE", "a{process_number}@escola.example")
    monkeypatch.setenv("SIGEE_STUDENT_EMAIL_REGEX", r"^a(?P<process_number>\d+)@escola.example$")
    monkeypatch.setenv("SIGEE_DIRECTOR_EMAIL_REGEX", r"^[a-z]+(?:\.[a-z]+)+@escola.example$")
    monkeypatch.setenv("SIGEE_TECHNICIAN_EMAIL_REGEX", r"^[a-z]+(?:-[a-z]+)+@escola.example$")
    monkeypatch.delenv("AUTH_ALLOWED_EMAIL_DOMAINS", raising=False)


def _ensure_school_year(code="2025/2026", **defaults):
    base_defaults = {
        "starts_on": "2025-09-01",
        "ends_on": "2026-07-31",
        "status": SchoolYear.STATUS_ACTIVE,
    }
    base_defaults.update(defaults)
    obj, _ = SchoolYear.objects.get_or_create(code=code, defaults=base_defaults)
    return obj


def _ensure_class_group(course, *, school_year=None, curricular_year=2, code="12A"):
    if school_year is None:
        school_year = _ensure_school_year()
    cg, _ = ClassGroup.objects.get_or_create(
        school_year=school_year,
        course=course,
        curricular_year=curricular_year,
        code=code,
        defaults={"label": f"{curricular_year}.º {code}", "is_active": True},
    )
    return cg


def _link_super_director_to_course(super_director, course):
    school_year = SchoolYear.objects.create(
        code=f"{course.code}{super_director.id or 'x'}",
        starts_on="2025-09-01",
        ends_on="2026-07-31",
        status=SchoolYear.STATUS_PLANNED,
    )
    group = OperationalGroup.objects.create(name=f"Grupo {course.code}", is_active=True)
    OperationalGroupMembership.objects.create(
        group=group,
        user=super_director,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    OperationalGroupCourse.objects.create(group=group, course=course)
    return group


class InviteApiTest(APITestCase):
    def setUp(self):
        self.director = User.objects.create_user(
            username="dir",
            email="dir@escola.example",
            password="pass",
            role="director",
        )
        self.director_profile = DirectorProfile.objects.create(user=self.director)
        self.url = reverse("invites-create")

    @patch("users.invite_views.send_student_invite_email")
    def test_create_invite(self, send_email):
        self.client.force_authenticate(user=self.director)
        course = Course.objects.create(name="TIS", code="TIS")
        cg = _ensure_class_group(course)
        assign_director_to_course(self.director, course, class_group=cg)
        payload = {
            "email": "a12345@escola.example",
            "role": "student",
            "meta": {
                "course_id": str(course.id),
                "class_group_id": cg.id,
                "school_year": "2025/2026", "curricular_year": 2,
                "nif": "291957064",
            },
        }
        resp = self.client.post(self.url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        invite = Invite.objects.get(email="a12345@escola.example")
        self.assertEqual(invite.meta.get("process_number"), "12345")

    @patch("users.invite_views.send_student_invite_email")
    def test_student_invite_rejects_unsupported_curricular_year(self, send_email):
        self.client.force_authenticate(user=self.director)
        course = Course.objects.create(name="TIS Unsupported", code="TIS4")
        CurricularYear.objects.update_or_create(value=4, defaults={"label": "4.º ano", "ordering": 4, "is_active": True})
        assign_director_to_course(self.director, course)
        payload = {
            "email": "a92345@escola.example",
            "role": "student",
            "meta": {
                "course_id": str(course.id),
                "class_group": "12A",
                "school_year": "2025/2026",
                "curricular_year": 4,
                "nif": "291957064",
            },
        }

        resp = self.client.post(self.url, payload, format="json")

        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(Invite.objects.filter(email="a92345@escola.example").exists())

    @patch("users.invite_views.send_student_invite_email")
    def test_create_student_invite_from_process_number(self, send_email):
        self.client.force_authenticate(user=self.director)
        course = Course.objects.create(name="TGPSI", code="TGPSI")
        cg = _ensure_class_group(course, code="12B")
        assign_director_to_course(self.director, course, class_group=cg)
        payload = {
            "process_number": "77777",
            "role": "student",
            "meta": {
                "course_id": str(course.id),
                "class_group_id": cg.id,
                "school_year": "2025/2026", "curricular_year": 2,
                "nif": "291957064",
            },
        }
        resp = self.client.post(self.url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        invite = Invite.objects.get(email="a77777@escola.example")
        self.assertEqual(invite.meta.get("process_number"), "77777")
        self.assertEqual(invite.meta.get("nif"), "291957064")
        self.assertEqual(invite.meta.get("school_year"), "2025/2026")
        self.assertEqual(invite.meta.get("course_id"), str(course.id))

    @patch("users.invite_views.send_student_invite_email")
    def test_create_student_invite_requires_nif(self, send_email):
        self.client.force_authenticate(user=self.director)
        course = Course.objects.create(name="TGEI", code="TGEI")
        cg = _ensure_class_group(course, code="11C")
        assign_director_to_course(self.director, course, class_group=cg)
        payload = {
            "process_number": "77881",
            "role": "student",
            "meta": {
                "course_id": str(course.id),
                "class_group_id": cg.id,
                "school_year": "2025/2026",
                "curricular_year": 2,
            },
        }
        resp = self.client.post(self.url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("nif", resp.data)

    @patch("users.invite_views.send_student_invite_email")
    def test_create_student_invite_accepts_numeric_course_id_in_meta(self, send_email):
        self.client.force_authenticate(user=self.director)
        course = Course.objects.create(name="TMEC", code="TMEC")
        cg = _ensure_class_group(course, code="11A")
        assign_director_to_course(self.director, course, class_group=cg)
        payload = {
            "process_number": "12291",
            "role": "student",
            "meta": {
                "course_id": course.id,
                "class_group_id": cg.id,
                "school_year": "2025/2026", "curricular_year": 2,
                "nif": "291957064",
            },
        }
        resp = self.client.post(self.url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        invite = Invite.objects.get(email="a12291@escola.example")
        self.assertEqual(invite.scope_school_year, "2025/2026")
        self.assertEqual(invite.scope_course_id, course.id)

    def test_student_invite_rejects_non_numeric_process_number(self):
        self.client.force_authenticate(user=self.director)
        course = Course.objects.create(name="TGPSI", code="TGPSI")
        assign_director_to_course(self.director, course)
        payload = {
            "process_number": "12A91",
            "role": "student",
            "meta": {
                "course_id": str(course.id),
                "class_group": "12B",
                "school_year": "2025/2026", "curricular_year": 2,
                "nif": "291957064",
            },
        }
        resp = self.client.post(self.url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(resp.data.get("detail"), "Número de processo inválido.")

    @patch("users.invite_views.send_student_invite_email")
    def test_super_director_can_create_invite(self, send_email):
        super_director = User.objects.create_user(
            username="sup",
            email="sup@escola.example",
            password="pass",
            role="super_director",
        )
        self.client.force_authenticate(user=super_director)
        course = Course.objects.create(name="ENG", code="ENG")
        school_year = _ensure_school_year()
        group = OperationalGroup.objects.create(
            name=f"Grupo {course.code}", is_active=True
        )
        OperationalGroupMembership.objects.create(
            group=group,
            user=super_director,
            role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
        )
        OperationalGroupCourse.objects.create(group=group, course=course)
        cg = _ensure_class_group(course, school_year=school_year, code="11B")
        payload = {
            "email": "a54321@escola.example",
            "role": "student",
            "meta": {
                "course_id": str(course.id),
                "class_group_id": cg.id,
                "school_year": "2025/2026", "curricular_year": 2,
                "nif": "291957064",
            },
        }
        resp = self.client.post(self.url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)

    def test_technician_cannot_create_invite(self):
        technician = User.objects.create_user(
            username="tech",
            email="tech@escola.example",
            password="pass",
            role="staff_technician",
        )
        self.client.force_authenticate(user=technician)
        resp = self.client.post(
            self.url,
            {"email": "a11111@escola.example", "role": "student"},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    @patch("users.invite_views.send_student_invite_email")
    def test_super_director_can_create_course_director_invite(self, send_email):
        super_director = User.objects.create_user(
            username="sup2",
            email="sup2@escola.example",
            password="pass",
            role="super_director",
        )
        self.client.force_authenticate(user=super_director)
        course = Course.objects.create(name="ENG", code="ENG")
        _link_super_director_to_course(super_director, course)
        payload = {
            "email": "joao.silva@escola.example",
            "target_role": "course_director",
            "course_ids": [course.id],
        }
        resp = self.client.post(self.url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        invite = Invite.objects.get(email="joao.silva@escola.example")
        self.assertEqual(invite.target_role, "course_director")
        self.assertTrue(InviteCourse.objects.filter(invite=invite, course=course).exists())

    @patch("users.invite_views.send_student_invite_email")
    def test_super_director_can_create_course_director_invite_without_courses(self, send_email):
        super_director = User.objects.create_user(
            username="sup2_no_scope",
            email="sup2_no_scope@escola.example",
            password="pass",
            role="super_director",
        )
        self.client.force_authenticate(user=super_director)
        payload = {
            "email": "sem.ambito@escola.example",
            "target_role": "course_director",
        }

        resp = self.client.post(self.url, payload, format="json")

        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        invite = Invite.objects.get(email="sem.ambito@escola.example")
        self.assertEqual(invite.target_role, "course_director")
        self.assertFalse(InviteCourse.objects.filter(invite=invite).exists())

    @patch("users.invite_views.send_student_invite_email")
    def test_super_director_can_create_course_director_invite_via_director_alias_endpoint(self, send_email):
        super_director = User.objects.create_user(
            username="sup2_alias",
            email="sup2_alias@escola.example",
            password="pass",
            role="super_director",
        )
        self.client.force_authenticate(user=super_director)
        course = Course.objects.create(name="MEC", code="MEC")
        _link_super_director_to_course(super_director, course)
        payload = {
            "email": "maria.silva@escola.example",
            "course_ids": [course.id],
        }
        resp = self.client.post("/api/invites/director/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        invite = Invite.objects.get(email="maria.silva@escola.example")
        self.assertEqual(invite.target_role, "course_director")

    @patch("users.invite_views.send_student_invite_email")
    def test_director_alias_endpoint_no_longer_requires_course(self, send_email):
        super_director = User.objects.create_user(
            username="sup2_alias_no_scope",
            email="sup2_alias_no_scope@escola.example",
            password="pass",
            role="super_director",
        )
        self.client.force_authenticate(user=super_director)

        resp = self.client.post(
            "/api/invites/director/",
            {"email": "sem.curso@escola.example"},
            format="json",
        )

        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        invite = Invite.objects.get(email="sem.curso@escola.example")
        self.assertEqual(invite.target_role, "course_director")
        self.assertFalse(InviteCourse.objects.filter(invite=invite).exists())

    def test_director_alias_endpoint_rejects_non_director_target_role(self):
        super_director = User.objects.create_user(
            username="sup2_alias_invalid",
            email="sup2_alias_invalid@escola.example",
            password="pass",
            role="super_director",
        )
        self.client.force_authenticate(user=super_director)
        resp = self.client.post(
            "/api/invites/director/",
            {"email": "nome-apelido@escola.example", "target_role": "staff_technician", "course_ids": [1]},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    @patch("users.invite_views.send_student_invite_email")
    def test_director_cannot_create_course_director_invite(self, send_email):
        self.client.force_authenticate(user=self.director)
        course = Course.objects.create(name="TIS", code="TIS")
        assign_director_to_course(self.director, course)
        payload = {
            "email": "joao.silva@escola.example",
            "target_role": "course_director",
            "course_ids": [course.id],
        }
        resp = self.client.post(self.url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    @patch("users.invite_views.send_student_invite_email")
    def test_course_director_invite_requires_dot_style_email(self, send_email):
        super_director = User.objects.create_user(
            username="sup3",
            email="sup3@escola.example",
            password="pass",
            role="super_director",
        )
        self.client.force_authenticate(user=super_director)
        course = Course.objects.create(name="ENG", code="ENG")
        _link_super_director_to_course(super_director, course)
        accepted = self.client.post(
            self.url,
            {"email": "nome.apelido@escola.example", "target_role": "course_director", "course_ids": [course.id]},
            format="json",
        )
        rejected = self.client.post(
            self.url,
            {"email": "nome-apelido@escola.example", "target_role": "course_director", "course_ids": [course.id]},
            format="json",
        )
        self.assertEqual(accepted.status_code, status.HTTP_201_CREATED)
        self.assertEqual(rejected.status_code, status.HTTP_400_BAD_REQUEST)

    @patch("users.invite_views.send_student_invite_email")
    def test_staff_technician_invite_requires_hyphen_style_email(self, send_email):
        super_director = User.objects.create_user(
            username="suptech",
            email="suptech@escola.example",
            password="pass",
            role="super_director",
        )
        self.client.force_authenticate(user=super_director)
        course = Course.objects.create(name="ENG", code="ENG")
        _link_super_director_to_course(super_director, course)
        accepted = self.client.post(
            self.url,
            {"email": "nome-apelido@escola.example", "target_role": "staff_technician", "course_ids": [course.id]},
            format="json",
        )
        rejected = self.client.post(
            self.url,
            {"email": "nome.apelido@escola.example", "target_role": "staff_technician", "course_ids": [course.id]},
            format="json",
        )
        self.assertEqual(accepted.status_code, status.HTTP_201_CREATED)
        self.assertEqual(rejected.status_code, status.HTTP_400_BAD_REQUEST)

    @patch("users.invite_views.send_student_invite_email")
    def test_student_like_email_rejected_for_staff(self, send_email):
        super_director = User.objects.create_user(
            username="sup4",
            email="sup4@escola.example",
            password="pass",
            role="super_director",
        )
        self.client.force_authenticate(user=super_director)
        course = Course.objects.create(name="ENG", code="ENG")
        _link_super_director_to_course(super_director, course)
        resp = self.client.post(
            self.url,
            {"email": "a12345@escola.example", "target_role": "staff_technician", "course_ids": [course.id]},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    @patch("users.invite_views.send_student_invite_email")
    def test_course_director_invite_no_longer_requires_courses(self, send_email):
        super_director = User.objects.create_user(
            username="sup5",
            email="sup5@escola.example",
            password="pass",
            role="super_director",
        )
        self.client.force_authenticate(user=super_director)
        resp = self.client.post(
            self.url,
            {"email": "nome.apelido@escola.example", "target_role": "course_director", "course_ids": []},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)

    def test_list_invites_scoped(self):
        other = User.objects.create_user(
            username="dir2",
            email="dir2@escola.example",
            password="pass",
            role="director",
        )
        Invite.objects.create(
            email="a@escola.example",
            role="student",
            status=Invite.STATUS_PENDING,
            token_hash=Invite.hash_token("tok1"),
            expires_at=timezone.now() + timedelta(days=7),
            created_by=self.director,
        )
        Invite.objects.create(
            email="b@escola.example",
            role="student",
            status=Invite.STATUS_PENDING,
            token_hash=Invite.hash_token("tok2"),
            expires_at=timezone.now() + timedelta(days=7),
            created_by=other,
        )
        self.client.force_authenticate(user=self.director)
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["count"], 1)
        self.assertEqual(len(resp.data["results"]), 1)

    def test_invite_requires_course_and_academic_year(self):
        course = Course.objects.create(name="TIS", code="TIS")
        cg = _ensure_class_group(course)
        assign_director_to_course(self.director, course, class_group=cg)
        self.client.force_authenticate(user=self.director)
        resp = self.client.post(self.url, {"email": "aluno@escola.example", "role": "student"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

        payload = {
            "email": "a12345@escola.example",
            "role": "student",
            "meta": {
                "course_id": str(course.id),
                "class_group_id": cg.id,
                "school_year": "2025/2026", "curricular_year": 2,
                "nif": "291957064",
            },
        }
        ok = self.client.post(self.url, payload, format="json")
        self.assertEqual(ok.status_code, status.HTTP_201_CREATED)

        invalid = self.client.post(
            self.url,
            {"email": "student@escola.example", "role": "student", "meta": payload["meta"]},
            format="json",
        )
        self.assertEqual(invalid.status_code, status.HTTP_400_BAD_REQUEST)

    def test_invite_accept_sets_student_number(self):
        SchoolYear.objects.create(
            code="2025/2026",
            starts_on="2025-09-01",
            ends_on="2026-07-31",
            status=SchoolYear.STATUS_ACTIVE,
        )
        course = Course.objects.create(name="TIS", code="TIS")
        assign_director_to_course(self.director, course)
        invite = Invite.objects.create(
            email="a67890@escola.example",
            role="student",
            status=Invite.STATUS_PENDING,
            token_hash=Invite.hash_token("tok1"),
            expires_at=timezone.now() + timedelta(days=7),
            created_by=self.director,
            sent_at=timezone.now(),
            meta={
                "course_id": str(course.id),
                "course_name": course.name,
                "class_group": "12A",
                "school_year": "2025/2026", "curricular_year": 2,
                "process_number": "67890",
                "nif": "291957064",
            },
        )
        user = User.objects.create_user(
            username="a67890",
            email="a67890@escola.example",
            role="student",
            password="pass",
        )
        self.client.force_authenticate(user=user)
        resp = self.client.post(reverse("invites-accept"), {"token": "tok1"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        profile = StudentProfile.objects.get(user=user)
        self.assertEqual(profile.student_number, "67890")
        self.assertEqual(profile.details.nif, "291957064")
        enrollment = StudentEnrollment.objects.get(student_profile=profile, school_year__code="2025/2026")
        self.assertEqual(enrollment.course, course)
        self.assertEqual(enrollment.class_group, "12A")

    def test_invite_validate_returns_target_role(self):
        invite = Invite.objects.create(
            email="joao.silva@escola.example",
            role="course_director",
            target_role="course_director",
            status=Invite.STATUS_PENDING,
            token_hash=Invite.hash_token("tok-validate"),
            expires_at=timezone.now() + timedelta(days=7),
            created_by=self.director,
        )
        self.client.force_authenticate(user=self.director)
        resp = self.client.get(f"/api/invites/validate/tok-validate/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data.get("target_role"), "course_director")

    @patch("users.invite_views.send_student_invite_email")
    def test_resend_invite(self, send_email):
        invite = Invite.objects.create(
            email="c@escola.example",
            role="student",
            status=Invite.STATUS_PENDING,
            token_hash=Invite.hash_token("tok3"),
            expires_at=timezone.now() + timedelta(days=7),
            created_by=self.director,
        )
        self.client.force_authenticate(user=self.director)
        resp = self.client.post(reverse("invites-resend", args=[invite.id]))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

    def test_revoke_invite(self):
        invite = Invite.objects.create(
            email="d@escola.example",
            role="student",
            status=Invite.STATUS_PENDING,
            token_hash=Invite.hash_token("tok4"),
            expires_at=timezone.now() + timedelta(days=7),
            created_by=self.director,
        )
        self.client.force_authenticate(user=self.director)
        resp = self.client.post(reverse("invites-revoke", args=[invite.id]))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        invite.refresh_from_db()
        self.assertEqual(invite.status, Invite.STATUS_REVOKED)

    def test_accept_invite(self):
        SchoolYear.objects.create(
            code="2025/2026",
            starts_on="2025-09-01",
            ends_on="2026-07-31",
            status=SchoolYear.STATUS_ACTIVE,
        )
        raw_token = "accept-token"
        course = Course.objects.create(name="Engenharia", code="ENG")
        invite = Invite.objects.create(
            email="a99999@escola.example",
            role="student",
            status=Invite.STATUS_PENDING,
            token_hash=Invite.hash_token(raw_token),
            expires_at=timezone.now() + timedelta(days=7),
            meta={
                "course_id": str(course.id),
                "course_name": course.name,
                "class_group": "A",
                "school_year": "2025/2026", "curricular_year": 2,
                "process_number": "99999",
                "curricular_year": 2,
            },
        )
        user = User.objects.create_user(
            username="a99999",
            email="a99999@escola.example",
            password="pass",
            role="student",
        )
        self.client.force_authenticate(user=user)
        resp = self.client.post(reverse("invites-accept"), {"token": raw_token}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        invite.refresh_from_db()
        self.assertEqual(invite.status, Invite.STATUS_ACCEPTED)
        profile = StudentProfile.objects.get(user=user)
        self.assertEqual(profile.curso, "Engenharia")
        self.assertEqual(profile.class_group, "A")
        self.assertEqual(profile.school_year, "2025/2026")
        self.assertEqual(profile.student_number, "99999")
        enrollment = StudentEnrollment.objects.get(student_profile=profile, school_year__code="2025/2026")
        self.assertEqual(enrollment.course, course)
        self.assertEqual(enrollment.class_group, "A")
        self.assertEqual(enrollment.curricular_year, 2)

    def test_accept_invite_updates_existing_enrollment_without_duplicate(self):
        school_year = SchoolYear.objects.create(
            code="2025/2026",
            starts_on="2025-09-01",
            ends_on="2026-07-31",
            status=SchoolYear.STATUS_ACTIVE,
        )
        course = Course.objects.create(name="Multimedia", code="MM")
        raw_token = "accept-update-token"
        invite = Invite.objects.create(
            email="a11111@escola.example",
            role="student",
            status=Invite.STATUS_PENDING,
            token_hash=Invite.hash_token(raw_token),
            expires_at=timezone.now() + timedelta(days=7),
            scope_course=course,
            scope_school_year=school_year.code,
            meta={
                "course_id": str(course.id),
                "course_name": course.name,
                "class_group": "B",
                "school_year": school_year.code,
                "process_number": "11111",
                "curricular_year": 3,
            },
        )
        user = User.objects.create_user(
            username="a11111",
            email="a11111@escola.example",
            password="pass",
            role="student",
        )
        profile = StudentProfile.objects.create(user=user, student_number="11111")
        StudentEnrollment.objects.create(
            student_profile=profile,
            school_year=school_year,
            course=course,
            class_group="A",
            curricular_year=1,
        )
        self.client.force_authenticate(user=user)
        resp = self.client.post(reverse("invites-accept"), {"token": raw_token}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(StudentEnrollment.objects.filter(student_profile=profile, school_year=school_year).count(), 1)
        enrollment = StudentEnrollment.objects.get(student_profile=profile, school_year=school_year)
        self.assertEqual(enrollment.class_group, "B")
        self.assertEqual(enrollment.curricular_year, 3)


class DirectorOnboardingFlowTests(APITestCase):
    def setUp(self):
        self.school_year = SchoolYear.objects.create(
            code="2025/2026",
            starts_on="2025-09-01",
            ends_on="2026-07-31",
            status=SchoolYear.STATUS_ACTIVE,
        )
        self.super_director = User.objects.create_user(
            username="super_onboarding",
            email="super.onboarding@escola.example",
            password="pass",
            role="super_director",
        )
        self.director = User.objects.create_user(
            username="director_onboarding",
            email="director.onboarding@escola.example",
            password="pass",
            role="course_director",
        )
        self.profile = DirectorProfile.objects.create(user=self.director)
        self.course = Course.objects.create(name="Informática", code="INF", active=True)

    def test_director_without_scope_gets_waiting_dashboard_state(self):
        self.client.force_authenticate(user=self.director)

        response = self.client.get(
            "/api/dashboard/operations/",
            HTTP_X_ACTING_CONTEXT="director",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["scope"]["school_year"], self.school_year.code)
        self.assertFalse(response.data["scope"]["has_operational_scope"])
        self.assertEqual(response.data["students"]["total"], 0)

    def test_director_without_scope_cannot_see_operational_enrollments(self):
        student_user = User.objects.create_user(
            username="student_no_scope",
            email="a10001@escola.example",
            password="pass",
            role="student",
        )
        student_profile = StudentProfile.objects.create(user=student_user, course=self.course)
        StudentEnrollment.objects.create(
            student_profile=student_profile,
            school_year=self.school_year,
            course=self.course,
            curricular_year=1,
            class_group="10INF-A",
        )
        self.client.force_authenticate(user=self.director)

        response = self.client.get(
            "/api/enrollments/",
            HTTP_X_ACTING_CONTEXT="director",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 0)

    def test_director_can_submit_onboarding_interest_and_notify_super_director(self):
        self.client.force_authenticate(user=self.director)

        response = self.client.post(
            "/api/director/onboarding-interest/",
            {
                "preferred_course": self.course.id,
                "note": "Tenho experiência na área de Informática.",
            },
            format="json",
            HTTP_X_ACTING_CONTEXT="director",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.onboarding_preferred_course, self.course)
        self.assertTrue(self.profile.onboarding_interest_submitted_at)
        self.assertTrue(
            Notification.objects.filter(
                recipient=self.super_director,
                type="director_onboarding_interest_submitted",
                metadata__director_id=self.director.id,
                metadata__preferred_course_id=self.course.id,
            ).exists()
        )

    def test_super_director_options_include_director_without_scope_and_interest(self):
        self.profile.onboarding_preferred_course = self.course
        self.profile.onboarding_note = "Disponível para Informática."
        self.profile.onboarding_interest_submitted_at = timezone.now()
        self.profile.save()
        self.client.force_authenticate(user=self.super_director)

        response = self.client.get("/api/super-director/groups/director-options/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        item = next(entry for entry in response.data if entry["id"] == self.director.id)
        self.assertTrue(item["onboarding_interest_submitted"])
        self.assertEqual(item["preferred_course"]["id"], self.course.id)
        self.assertEqual(item["onboarding_note"], "Disponível para Informática.")
