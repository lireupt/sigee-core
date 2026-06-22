from datetime import date

from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import Internship
from users.models import (
    CompanyCourseScope,
    CompanyProfile,
    CompanySchoolYearActivation,
    CompanyTutor,
    Course,
    Notification,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
    User,
)
from users.services.notification_types import NotificationType


def _payload(course):
    return {
        "course": course.id,
        "title": "Suporte técnico",
        "description": "Apoio técnico e manutenção de equipamentos.",
        "location": "Cidade Exemplo",
        "slots": 1,
        "required_skills": "Redes, hardware",
        "suggested_time_start": "09:00",
        "suggested_time_end": "17:00",
        "suggested_break_minutes": 60,
        "suggested_total_minutes": 420,
        "suggested_notes": "Horário ajustável.",
        "suggested_days": [
            {"weekday": "mon", "expected_hours": 7, "is_active": True},
            {"weekday": "tue", "expected_hours": 7, "is_active": True},
        ],
    }


class CompanyTutorProposalApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.school_year = SchoolYear.objects.create(
            code="2025/2026",
            starts_on=date(2025, 9, 1),
            ends_on=date(2026, 8, 31),
            status=SchoolYear.STATUS_ACTIVE,
        )
        self.course = Course.objects.create(name="Informática", code="INF")
        self.other_course = Course.objects.create(name="Gestão", code="GES")
        self.company_user = User.objects.create_user(
            username="company",
            email="company@example.com",
            role="company",
            password="pass",
        )
        self.company = CompanyProfile.objects.create(
            user=self.company_user,
            nif="501000001",
            legal_name="ByteRepair",
            company_email="company@example.com",
            contact_name="Empresa",
            contact_email="company@example.com",
            status=CompanyProfile.STATUS_APPROVED,
            activation_status=CompanyProfile.ACTIVATION_ACTIVE,
        )
        CompanyCourseScope.objects.create(
            company=self.company,
            course=self.course,
            school_year=self.school_year,
            is_active=True,
        )
        CompanySchoolYearActivation.objects.create(
            company=self.company,
            school_year=self.school_year,
            is_active=True,
        )
        self.other_company_user = User.objects.create_user(
            username="other_company",
            email="other-company@example.com",
            role="company",
            password="pass",
        )
        self.other_company = CompanyProfile.objects.create(
            user=self.other_company_user,
            nif="501000002",
            legal_name="Outra Empresa",
            company_email="other-company@example.com",
            contact_name="Outra Empresa",
            contact_email="other-company@example.com",
            status=CompanyProfile.STATUS_APPROVED,
            activation_status=CompanyProfile.ACTIVATION_ACTIVE,
        )
        self.tutor_user = User.objects.create_user(
            username="tutor",
            email="tutor@example.com",
            role="company_tutor",
            password="pass",
            first_name="Luis",
            last_name="Carvalho",
        )
        self.tutor = CompanyTutor.objects.create(user=self.tutor_user, company=self.company, is_active=True)
        self.other_tutor_user = User.objects.create_user(
            username="other_tutor",
            email="other-tutor@example.com",
            role="company_tutor",
            password="pass",
        )
        CompanyTutor.objects.create(user=self.other_tutor_user, company=self.company, is_active=True)
        self.student_user = User.objects.create_user(
            username="student",
            email="student@example.com",
            role="student",
            password="pass",
        )
        self.director = self._director(role=OperationalGroupMembership.ROLE_DIRECTOR, email="director@example.com")
        self.super_director = self._director(role=OperationalGroupMembership.ROLE_SUPERVISOR, email="super@example.com")

    def _director(self, *, role, email):
        from tests.helpers.director_scope import (
            assign_director_to_course,
            assign_super_director_to_course,
        )

        user = User.objects.create_user(
            username=email.split("@")[0],
            email=email,
            role="director" if role == OperationalGroupMembership.ROLE_DIRECTOR else "super_director",
            password="pass",
        )
        if role == OperationalGroupMembership.ROLE_SUPERVISOR:
            assign_super_director_to_course(
                user,
                self.course,
                group_name=f"Grupo {email}",
            )
        else:
            assign_director_to_course(
                user,
                self.course,
                school_year=getattr(self, "school_year", None),
                curricular_year=2,
                class_group_code=f"2A-{self.course.code}-{email}",
                group_name=f"Grupo {email}",
            )
        return user

    def _create_as(self, user, course=None):
        self.client.force_authenticate(user=user)
        return self.client.post("/api/internships/", _payload(course or self.course), format="json")

    def _submit_as(self, user, internship_id):
        self.client.force_authenticate(user=user)
        return self.client.post(f"/api/internships/{internship_id}/submit/", {}, format="json")

    def test_company_creates_proposal_as_before(self):
        response = self._create_as(self.company_user)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        internship = Internship.objects.get(pk=response.data["id"])
        self.assertEqual(internship.company_id, self.company.id)
        self.assertEqual(internship.created_by_id, self.company_user.id)
        self.assertEqual(internship.status, Internship.STATUS_DRAFT)

    def test_active_company_tutor_creates_proposal_for_own_company(self):
        response = self._create_as(self.tutor_user)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        internship = Internship.objects.get(pk=response.data["id"])
        self.assertEqual(internship.company_id, self.company.id)
        self.assertEqual(internship.created_by_id, self.tutor_user.id)
        self.assertEqual(internship.status, Internship.STATUS_DRAFT)
        self.assertEqual(response.data["created_by_email"], self.tutor_user.email)
        self.assertTrue(response.data["created_by_me"])
        self.assertTrue(response.data["can_edit"])
        self.assertTrue(response.data["can_submit"])

    def test_tutor_cannot_force_company_through_payload(self):
        payload = _payload(self.course)
        payload["company"] = str(self.other_company.uuid)
        payload["company_id"] = self.other_company.id
        self.client.force_authenticate(user=self.tutor_user)

        response = self.client.post("/api/internships/", payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        internship = Internship.objects.get(pk=response.data["id"])
        self.assertEqual(internship.company_id, self.company.id)
        self.assertNotEqual(internship.company_id, self.other_company.id)

    def test_inactive_tutor_is_blocked(self):
        self.tutor.is_active = False
        self.tutor.save(update_fields=["is_active", "updated_at"])

        response = self._create_as(self.tutor_user)

        self.assertIn(response.status_code, {status.HTTP_400_BAD_REQUEST, status.HTTP_403_FORBIDDEN})
        self.assertFalse(Internship.objects.filter(created_by=self.tutor_user).exists())

    def test_tutor_without_company_tutor_profile_is_blocked(self):
        orphan_tutor = User.objects.create_user(
            username="orphan_tutor",
            email="orphan@example.com",
            role="company_tutor",
            password="pass",
        )

        response = self._create_as(orphan_tutor)

        self.assertIn(response.status_code, {status.HTTP_400_BAD_REQUEST, status.HTTP_403_FORBIDDEN})
        self.assertFalse(Internship.objects.filter(created_by=orphan_tutor).exists())

    def test_tutor_cannot_create_for_unallowed_company_course(self):
        response = self._create_as(self.tutor_user, course=self.other_course)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(Internship.objects.filter(created_by=self.tutor_user, course=self.other_course).exists())

    def test_company_tutor_and_school_roles_see_tutor_created_proposal_as_company_proposal(self):
        created = self._create_as(self.tutor_user)
        internship_id = created.data["id"]

        self.client.force_authenticate(user=self.company_user)
        company_detail = self.client.get(f"/api/internships/{internship_id}/")
        self.assertEqual(company_detail.status_code, status.HTTP_200_OK)
        self.assertEqual(company_detail.data["company"], str(self.company.uuid))

        self.client.force_authenticate(user=self.tutor_user)
        tutor_detail = self.client.get(f"/api/internships/{internship_id}/")
        self.assertEqual(tutor_detail.status_code, status.HTTP_200_OK)
        self.assertEqual(tutor_detail.data["created_by_email"], self.tutor_user.email)

        self.client.force_authenticate(user=self.director)
        director_detail = self.client.get(
            f"/api/internships/{internship_id}/",
            HTTP_X_ACTING_CONTEXT="director",
        )
        self.assertEqual(director_detail.status_code, status.HTTP_200_OK)

        self.client.force_authenticate(user=self.super_director)
        super_detail = self.client.get(
            f"/api/internships/{internship_id}/",
            HTTP_X_ACTING_CONTEXT="super_director",
        )
        self.assertEqual(super_detail.status_code, status.HTTP_200_OK)

    def test_company_can_filter_proposals_by_origin(self):
        company_created = self._create_as(self.company_user)
        tutor_created = self._create_as(self.tutor_user)
        other_tutor_created = self._create_as(self.other_tutor_user)

        self.client.force_authenticate(user=self.company_user)
        company_response = self.client.get("/api/internships/", {"origin": "company"})
        tutor_response = self.client.get("/api/internships/", {"origin": "tutor"})

        self.assertEqual(company_response.status_code, status.HTTP_200_OK)
        self.assertEqual(tutor_response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            {item["id"] for item in company_response.data["results"]},
            {company_created.data["id"]},
        )
        self.assertEqual(
            {item["id"] for item in tutor_response.data["results"]},
            {tutor_created.data["id"], other_tutor_created.data["id"]},
        )

    def test_tutor_filters_show_company_and_only_authenticated_tutor_proposals(self):
        company_created = self._create_as(self.company_user)
        own_tutor_created = self._create_as(self.tutor_user)
        other_tutor_created = self._create_as(self.other_tutor_user)

        self.client.force_authenticate(user=self.tutor_user)
        all_response = self.client.get("/api/internships/", {"origin": "all"})
        company_response = self.client.get("/api/internships/", {"origin": "company"})
        tutor_response = self.client.get("/api/internships/", {"origin": "tutor"})

        self.assertEqual(all_response.status_code, status.HTTP_200_OK)
        self.assertEqual(company_response.status_code, status.HTTP_200_OK)
        self.assertEqual(tutor_response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            {item["id"] for item in all_response.data["results"]},
            {company_created.data["id"], own_tutor_created.data["id"]},
        )
        self.assertEqual(
            {item["id"] for item in company_response.data["results"]},
            {company_created.data["id"]},
        )
        self.assertEqual(
            {item["id"] for item in tutor_response.data["results"]},
            {own_tutor_created.data["id"]},
        )
        self.assertNotIn(other_tutor_created.data["id"], {item["id"] for item in all_response.data["results"]})

    def test_origin_filter_combines_with_status_and_pagination(self):
        own_tutor_created = self._create_as(self.tutor_user)
        self._create_as(self.company_user)
        self._submit_as(self.tutor_user, own_tutor_created.data["id"])

        self.client.force_authenticate(user=self.tutor_user)
        response = self.client.get(
            "/api/internships/",
            {"origin": "tutor", "status": "submitted", "page": 1, "page_size": 1},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(response.data["results"][0]["id"], own_tutor_created.data["id"])
        self.assertEqual(response.data["results"][0]["status"], Internship.STATUS_SUBMITTED)

    def test_tutor_can_edit_only_own_draft_proposals(self):
        created_by_other_tutor = self._create_as(self.other_tutor_user)

        self.client.force_authenticate(user=self.tutor_user)
        blocked = self.client.patch(
            f"/api/internships/{created_by_other_tutor.data['id']}/",
            {"title": "Tentativa indevida"},
            format="json",
        )
        self.assertEqual(blocked.status_code, status.HTTP_403_FORBIDDEN)

        created_by_self = self._create_as(self.tutor_user)
        allowed = self.client.patch(
            f"/api/internships/{created_by_self.data['id']}/",
            {"title": "Proposta revista"},
            format="json",
        )
        self.assertEqual(allowed.status_code, status.HTTP_200_OK)
        self.assertEqual(allowed.data["title"], "Proposta revista")

    def test_tutor_can_submit_only_own_draft_proposal(self):
        created_by_other_tutor = self._create_as(self.other_tutor_user)

        blocked = self._submit_as(self.tutor_user, created_by_other_tutor.data["id"])
        self.assertEqual(blocked.status_code, status.HTTP_403_FORBIDDEN)

        created_by_self = self._create_as(self.tutor_user)
        allowed = self._submit_as(self.tutor_user, created_by_self.data["id"])
        self.assertEqual(allowed.status_code, status.HTTP_200_OK)
        self.assertEqual(allowed.data["status"], Internship.STATUS_SUBMITTED)
        self.assertFalse(allowed.data["can_edit"])
        self.assertFalse(allowed.data["can_submit"])

    def test_inactive_tutor_cannot_edit_or_submit_existing_draft(self):
        created = self._create_as(self.tutor_user)
        self.tutor.is_active = False
        self.tutor.save(update_fields=["is_active", "updated_at"])

        self.client.force_authenticate(user=self.tutor_user)
        edit_response = self.client.patch(
            f"/api/internships/{created.data['id']}/",
            {"title": "Bloqueado"},
            format="json",
        )
        submit_response = self.client.post(f"/api/internships/{created.data['id']}/submit/", {}, format="json")

        self.assertIn(edit_response.status_code, {status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND})
        self.assertIn(submit_response.status_code, {status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND})
        self.assertEqual(Internship.objects.get(pk=created.data["id"]).status, Internship.STATUS_DRAFT)

    def test_company_edits_and_submits_draft_created_by_tutor(self):
        created = self._create_as(self.tutor_user)

        self.client.force_authenticate(user=self.company_user)
        edit_response = self.client.patch(
            f"/api/internships/{created.data['id']}/",
            {"title": "Revista pela empresa"},
            format="json",
        )
        submit_response = self.client.post(f"/api/internships/{created.data['id']}/submit/", {}, format="json")

        self.assertEqual(edit_response.status_code, status.HTTP_200_OK)
        self.assertEqual(edit_response.data["title"], "Revista pela empresa")
        self.assertEqual(submit_response.status_code, status.HTTP_200_OK)
        self.assertEqual(submit_response.data["status"], Internship.STATUS_SUBMITTED)
        self.assertEqual(Internship.objects.get(pk=created.data["id"]).created_by_id, self.tutor_user.id)

    def test_student_cannot_create_proposal(self):
        response = self._create_as(self.student_user)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(Internship.objects.filter(created_by=self.student_user).exists())

    def test_director_cannot_create_proposal_through_company_endpoint(self):
        response = self._create_as(self.director)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(Internship.objects.filter(created_by=self.director).exists())

    def test_super_director_cannot_create_proposal_through_company_endpoint(self):
        response = self._create_as(self.super_director)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(Internship.objects.filter(created_by=self.super_director).exists())

    def test_tutor_creation_notifies_company_once(self):
        response = self._create_as(self.tutor_user)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        notifications = Notification.objects.filter(
            recipient=self.company_user,
            type=NotificationType.PROPOSAL_CREATED,
            metadata__internship_id=str(response.data["id"]),
        )
        self.assertEqual(notifications.count(), 1)
        self.assertIn("tutor", notifications.first().message.lower())
