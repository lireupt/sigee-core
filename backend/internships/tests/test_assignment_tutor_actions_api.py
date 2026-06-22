from unittest import mock

import pytest
from django.test import TestCase
from rest_framework.test import APIClient

from internships.models import (
    AssignmentOperationalResponsibilityHistory,
    InternshipAssignment,
    InternshipDailyLog,
    InternshipExpectedLogDay,
    InternshipFinalEvaluation,
)
from internships.tests.test_operational_responsibility_service import (
    _assignment,
    _company,
    _course,
    _director_scope,
    _school_year,
    _tutor,
)
from users.models import (
    CompanyTutor,
    CurricularYear,
    DirectorCourse,
    DirectorProfile,
    Notification,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupCourseDirectorAssignment,
    OperationalGroupMembership,
    User,
)
from users.services import notification_identities
from users.services.notification_targets import tutor_assignment_url
from users.services.notification_types import NotificationType


ASSIGNMENTS_BASE = "/api/assignments"


def _client_for(user, *, acting_context=None):
    client = APIClient()
    client.force_authenticate(user)
    if acting_context:
        client.defaults["HTTP_X_ACTING_CONTEXT"] = acting_context
    return client


def _assignment_identity(assignment):
    return notification_identities.assignment_operational_identity(assignment).metadata


def _unread(recipient, notification_type, assignment=None):
    qs = Notification.objects.filter(
        recipient=recipient,
        type=notification_type,
        is_read=False,
        deleted_at__isnull=True,
    )
    if assignment is not None:
        qs = qs.filter(metadata__assignment_id=str(assignment.id))
    return qs


class AssignmentTutorActionsApiTests(TestCase):
    def test_company_assigns_tutor_through_generic_assignment_action(self):
        year = _school_year()
        course = _course("API01")
        company = _company("api_company_assign", school_year=year)
        assignment = _assignment(
            company,
            course,
            year,
            "api_company_assign",
            status=InternshipAssignment.STATUS_ACCEPTED,
        )
        tutor_user, tutor = _tutor(company, "api_company_assign")

        response = _client_for(company.user).post(
            f"{ASSIGNMENTS_BASE}/{assignment.id}/assign-tutor/",
            {"company_tutor": tutor.id, "reason": "Atribuição inicial"},
            format="json",
        )

        assert response.status_code == 200, response.content
        assignment.refresh_from_db()
        assert assignment.company_tutor_id == tutor_user.id
        assert assignment.assignment_operational_state == InternshipAssignment.OPERATIONAL_ASSIGNED_TO_TUTOR
        assert AssignmentOperationalResponsibilityHistory.objects.filter(
            assignment=assignment,
            previous_company_tutor__isnull=True,
            new_company_tutor=tutor_user,
        ).count() == 1

    def test_company_removes_tutor_through_generic_assignment_action(self):
        year = _school_year()
        course = _course("API02")
        company = _company("api_company_remove", school_year=year)
        assignment = _assignment(
            company,
            course,
            year,
            "api_company_remove",
            status=InternshipAssignment.STATUS_ACCEPTED,
        )
        tutor_user, tutor = _tutor(company, "api_company_remove")
        assignment.company_tutor = tutor_user
        assignment.assignment_operational_state = InternshipAssignment.OPERATIONAL_ASSIGNED_TO_TUTOR
        assignment.save(update_fields=["company_tutor", "assignment_operational_state"])

        response = _client_for(company.user).post(
            f"{ASSIGNMENTS_BASE}/{assignment.id}/remove-tutor/",
            {"reason": "Tutor indisponível"},
            format="json",
        )

        assert response.status_code == 200, response.content
        assignment.refresh_from_db()
        assert assignment.company_tutor_id is None
        assert assignment.assignment_operational_state == InternshipAssignment.OPERATIONAL_NEEDS_REASSIGNMENT

    def test_director_assigns_tutor_inside_scope_and_history_records_actor(self):
        year = _school_year()
        course = _course("API03")
        company = _company("api_director_assign", school_year=year)
        assignment = _assignment(
            company,
            course,
            year,
            "api_director_assign",
            status=InternshipAssignment.STATUS_ACCEPTED,
        )
        tutor_user, tutor = _tutor(company, "api_director_assign")
        director = User.objects.create_user(
            username="api_director",
            email="api_director@test.local",
            role="director",
            password="pass",
        )
        _director_scope(director, course)

        response = _client_for(director, acting_context="director").post(
            f"{ASSIGNMENTS_BASE}/{assignment.id}/assign-tutor/",
            {"company_tutor": tutor.id, "reason": "Intervenção DC"},
            format="json",
        )

        assert response.status_code == 200, response.content
        assignment.refresh_from_db()
        assert assignment.company_tutor_id == tutor_user.id
        history = AssignmentOperationalResponsibilityHistory.objects.get(assignment=assignment)
        assert history.changed_by_id == director.id

    def test_director_creates_assignment_with_initial_tutor(self):
        year = _school_year()
        course = _course("API03C")
        company = _company("api_director_create_with_tutor", school_year=year)
        existing = _assignment(
            company,
            course,
            year,
            "api_director_create_with_tutor",
            status=InternshipAssignment.STATUS_CANCELLED,
        )
        internship = existing.internship
        student = existing.enrollment.student_profile.user
        existing.delete()
        tutor_user, tutor = _tutor(company, "api_director_create_with_tutor")
        director = User.objects.create_user(
            username="api_director_create_with_tutor",
            email="api_director_create_with_tutor@test.local",
            role="director",
            password="pass",
        )
        _director_scope(director, course)

        response = _client_for(director, acting_context="director").post(
            ASSIGNMENTS_BASE + "/",
            {
                "internship_id": str(internship.id),
                "student_id": student.id,
                "company_tutor": tutor.id,
            },
            format="json",
        )

        assert response.status_code == 201, response.content
        assignment = InternshipAssignment.objects.get(pk=response.json()["id"])
        assert assignment.company_tutor_id == tutor_user.id
        assert assignment.assignment_operational_state == InternshipAssignment.OPERATIONAL_ASSIGNED_TO_TUTOR
        assert AssignmentOperationalResponsibilityHistory.objects.filter(
            assignment=assignment,
            previous_company_tutor__isnull=True,
            new_company_tutor=tutor_user,
            changed_by=director,
        ).count() == 1

    def test_accepting_assignment_without_tutor_syncs_needs_reassignment_and_notifies_company(self):
        year = _school_year()
        course = _course("API03N")
        company = _company("api_accept_needs_tutor", school_year=year)
        assignment = _assignment(
            company,
            course,
            year,
            "api_accept_needs_tutor",
            status=InternshipAssignment.STATUS_PROPOSED,
        )
        student = assignment.enrollment.student_profile.user

        response = _client_for(student).post(
            f"{ASSIGNMENTS_BASE}/{assignment.id}/accept/",
            {},
            format="json",
        )

        assert response.status_code == 200, response.content
        assignment.refresh_from_db()
        assert assignment.status == InternshipAssignment.STATUS_ACCEPTED
        assert assignment.company_tutor_id is None
        assert assignment.assignment_operational_state == InternshipAssignment.OPERATIONAL_NEEDS_REASSIGNMENT
        assert _unread(company.user, NotificationType.ASSIGNMENT_NEEDS_REASSIGNMENT, assignment).count() == 1

    def test_accepting_assignment_without_tutor_stays_institutional_when_tutors_are_disabled(self):
        year = _school_year()
        course = _course("API03I")
        company = _company("api_accept_institutional", uses_tutors=False, school_year=year)
        assignment = _assignment(
            company,
            course,
            year,
            "api_accept_institutional",
            status=InternshipAssignment.STATUS_PROPOSED,
        )
        student = assignment.enrollment.student_profile.user

        response = _client_for(student).post(
            f"{ASSIGNMENTS_BASE}/{assignment.id}/accept/",
            {},
            format="json",
        )

        assert response.status_code == 200, response.content
        assignment.refresh_from_db()
        assert assignment.status == InternshipAssignment.STATUS_ACCEPTED
        assert assignment.assignment_operational_state == InternshipAssignment.OPERATIONAL_INSTITUTIONAL_COMPANY

    def test_director_create_assignment_rejects_invalid_initial_tutor(self):
        year = _school_year()
        course = _course("API03F")
        company = _company("api_director_create_invalid_tutor", school_year=year)
        other_company = _company("api_director_create_invalid_tutor_other", school_year=year)
        existing = _assignment(
            company,
            course,
            year,
            "api_director_create_invalid_tutor",
            status=InternshipAssignment.STATUS_CANCELLED,
        )
        internship = existing.internship
        student = existing.enrollment.student_profile.user
        existing.delete()
        _, foreign_tutor = _tutor(other_company, "api_director_create_invalid_tutor")
        director = User.objects.create_user(
            username="api_director_create_invalid_tutor",
            email="api_director_create_invalid_tutor@test.local",
            role="director",
            password="pass",
        )
        _director_scope(director, course)

        response = _client_for(director, acting_context="director").post(
            ASSIGNMENTS_BASE + "/",
            {
                "internship_id": str(internship.id),
                "student_id": student.id,
                "company_tutor": foreign_tutor.id,
            },
            format="json",
        )

        assert response.status_code == 400, response.content
        assert InternshipAssignment.objects.filter(internship=internship).count() == 0

    @pytest.mark.skip(
        reason=(
            "Legacy DirectorCourse fallback removed: scope must come from "
            "OperationalGroupCourseDirectorAssignment with a class_group."
        )
    )
    def test_director_assigns_tutor_with_legacy_course_scope_when_group_assignment_is_empty(self):
        year = _school_year()
        course = _course("API03L")
        company = _company("api_director_legacy_assign", school_year=year)
        assignment = _assignment(
            company,
            course,
            year,
            "api_director_legacy_assign",
            status=InternshipAssignment.STATUS_ACCEPTED,
        )
        tutor_user, tutor = _tutor(company, "api_director_legacy_assign")
        director = User.objects.create_user(
            username="api_director_legacy",
            email="api_director_legacy@test.local",
            role="director",
            password="pass",
        )
        DirectorProfile.objects.create(user=director, is_active=True)
        DirectorCourse.objects.create(
            director=director.director_profile,
            course=course,
            school_year=year,
            is_active=True,
        )
        group = OperationalGroup.objects.create(name="Grupo legado API03L", is_active=True)
        OperationalGroupMembership.objects.create(
            group=group,
            user=director,
            role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
        )
        group_course = OperationalGroupCourse.objects.create(group=group, course=course)
        other_director = User.objects.create_user(
            username="api_director_legacy_other",
            email="api_director_legacy_other@test.local",
            role="director",
            password="pass",
        )
        curricular_year, _ = CurricularYear.objects.get_or_create(
            value=3,
            defaults={"label": "3.º ano", "ordering": 3},
        )
        OperationalGroupCourseDirectorAssignment.objects.create(
            group_course=group_course,
            curricular_year=curricular_year,
            director=other_director,
        )

        response = _client_for(director, acting_context="director").post(
            f"{ASSIGNMENTS_BASE}/{assignment.id}/assign-tutor/",
            {"company_tutor": tutor.id, "reason": "Intervenção DC"},
            format="json",
        )

        assert response.status_code == 200, response.content
        assignment.refresh_from_db()
        assert assignment.company_tutor_id == tutor_user.id

    def test_director_outside_scope_is_blocked(self):
        year = _school_year()
        course = _course("API04")
        other_course = _course("API04B")
        company = _company("api_director_blocked", school_year=year)
        assignment = _assignment(
            company,
            course,
            year,
            "api_director_blocked",
            status=InternshipAssignment.STATUS_ACCEPTED,
        )
        _, tutor = _tutor(company, "api_director_blocked")
        director = User.objects.create_user(
            username="api_director_outside",
            email="api_director_outside@test.local",
            role="director",
            password="pass",
        )
        _director_scope(director, other_course)

        response = _client_for(director, acting_context="director").post(
            f"{ASSIGNMENTS_BASE}/{assignment.id}/assign-tutor/",
            {"company_tutor": tutor.id},
            format="json",
        )

        assert response.status_code in {403, 404}, response.content
        assignment.refresh_from_db()
        assert assignment.company_tutor_id is None

    def test_super_director_assigns_and_removes_tutor_inside_governance(self):
        year = _school_year()
        course = _course("API05")
        company = _company("api_super", school_year=year)
        assignment = _assignment(
            company,
            course,
            year,
            "api_super",
            status=InternshipAssignment.STATUS_ACCEPTED,
        )
        tutor_user, tutor = _tutor(company, "api_super")
        super_director = User.objects.create_user(
            username="api_super_director",
            email="api_super_director@test.local",
            role="super_director",
            password="pass",
        )
        _director_scope(
            super_director,
            course,
            role=OperationalGroupMembership.ROLE_SUPERVISOR,
        )
        client = _client_for(super_director, acting_context="super_director")

        assign_response = client.post(
            f"{ASSIGNMENTS_BASE}/{assignment.id}/assign-tutor/",
            {"company_tutor": tutor.id, "reason": "Intervenção SuperDC"},
            format="json",
        )
        remove_response = client.post(
            f"{ASSIGNMENTS_BASE}/{assignment.id}/remove-tutor/",
            {"reason": "Reorganização interna"},
            format="json",
        )

        assert assign_response.status_code == 200, assign_response.content
        assert remove_response.status_code == 200, remove_response.content
        assignment.refresh_from_db()
        assert assignment.company_tutor_id is None
        assert assignment.assignment_operational_state == InternshipAssignment.OPERATIONAL_NEEDS_REASSIGNMENT
        assert AssignmentOperationalResponsibilityHistory.objects.filter(
            assignment=assignment,
            previous_company_tutor__isnull=True,
            new_company_tutor=tutor_user,
            changed_by=super_director,
        ).exists()

    def test_tutor_and_student_cannot_manage_assignment_tutor(self):
        year = _school_year()
        course = _course("API06")
        company = _company("api_forbidden", school_year=year)
        assignment = _assignment(
            company,
            course,
            year,
            "api_forbidden",
            status=InternshipAssignment.STATUS_ACCEPTED,
        )
        tutor_user, tutor = _tutor(company, "api_forbidden")
        other_tutor_user, _ = _tutor(company, "api_forbidden_other")
        assignment.company_tutor = tutor_user
        assignment.assignment_operational_state = InternshipAssignment.OPERATIONAL_ASSIGNED_TO_TUTOR
        assignment.save(update_fields=["company_tutor", "assignment_operational_state"])
        student = assignment.enrollment.student_profile.user

        for user in (tutor_user, other_tutor_user, student):
            assign_response = _client_for(user).post(
                f"{ASSIGNMENTS_BASE}/{assignment.id}/assign-tutor/",
                {"company_tutor": tutor.id},
                format="json",
            )
            remove_response = _client_for(user).post(
                f"{ASSIGNMENTS_BASE}/{assignment.id}/remove-tutor/",
                {"reason": "Tentativa indevida"},
                format="json",
            )
            assert assign_response.status_code in {403, 404}, assign_response.content
            assert remove_response.status_code in {403, 404}, remove_response.content

        assignment.refresh_from_db()
        assert assignment.company_tutor_id == tutor_user.id

    def test_invalid_tutors_are_rejected_by_generic_action(self):
        year = _school_year()
        course = _course("API07")
        company = _company("api_invalid", school_year=year)
        other_company = _company("api_invalid_other", school_year=year)
        assignment = _assignment(
            company,
            course,
            year,
            "api_invalid",
            status=InternshipAssignment.STATUS_ACCEPTED,
        )
        _, inactive = _tutor(company, "api_invalid_inactive", is_active=False)
        _, foreign = _tutor(other_company, "api_invalid_foreign")
        wrong_role_user = User.objects.create_user(
            username="api_invalid_wrong_role",
            email="api_invalid_wrong_role@test.local",
            role="company",
            password="pass",
        )
        wrong_role = CompanyTutor(user=wrong_role_user, company=company, is_active=True)
        CompanyTutor.objects.bulk_create([wrong_role])
        client = _client_for(company.user)

        for invalid_tutor in (inactive, foreign, wrong_role):
            response = client.post(
                f"{ASSIGNMENTS_BASE}/{assignment.id}/assign-tutor/",
                {"company_tutor": invalid_tutor.id},
                format="json",
            )
            assert response.status_code == 400, response.content

        assignment.refresh_from_db()
        assert assignment.company_tutor_id is None

    def test_assignment_artifacts_are_preserved_when_tutor_changes_through_api(self):
        year = _school_year()
        course = _course("API08")
        company = _company("api_integrity", school_year=year)
        assignment = _assignment(
            company,
            course,
            year,
            "api_integrity",
            status=InternshipAssignment.STATUS_ACCEPTED,
        )
        old_user, old_tutor = _tutor(company, "api_integrity_old")
        _, new_tutor = _tutor(company, "api_integrity_new")
        assignment.company_tutor = old_user
        assignment.assignment_operational_state = InternshipAssignment.OPERATIONAL_ASSIGNED_TO_TUTOR
        assignment.status = InternshipAssignment.STATUS_COMPLETED
        assignment.save(update_fields=["company_tutor", "assignment_operational_state", "status"])
        daily_log = InternshipDailyLog.ensure_for_assignment(assignment)
        expected_day = InternshipExpectedLogDay.objects.create(
            assignment=assignment,
            daily_log=daily_log,
            expected_date="2025-10-02",
            expected_hours="1.00",
            source_weekday="thu",
        )
        evaluation = InternshipFinalEvaluation.objects.create(
            assignment=assignment,
            tutor_name="Tutor original",
            tutor_phone="910000000",
            attendance_punctuality=10,
            interpersonal_relationship=10,
            integration_company_culture=10,
            initiative=10,
            technical_domain=10,
            rigor_quality=10,
            safety_rules=10,
            technical_competences=10,
            report=10,
        )
        expected_days_before = InternshipExpectedLogDay.objects.filter(assignment=assignment).count()

        response = _client_for(company.user).post(
            f"{ASSIGNMENTS_BASE}/{assignment.id}/assign-tutor/",
            {"company_tutor": new_tutor.id, "reason": "Substituição"},
            format="json",
        )

        assert response.status_code == 200, response.content
        assert InternshipDailyLog.objects.get(pk=daily_log.pk).assignment_id == assignment.id
        assert InternshipExpectedLogDay.objects.get(pk=expected_day.pk).assignment_id == assignment.id
        assert InternshipExpectedLogDay.objects.filter(assignment=assignment).count() == expected_days_before
        evaluation.refresh_from_db()
        assert evaluation.tutor_name == "Tutor original"

    def test_assignment_tutor_actions_emit_minimal_notifications(self):
        year = _school_year()
        course = _course("API09")
        company = _company("api_notifications", school_year=year)
        assignment = _assignment(
            company,
            course,
            year,
            "api_notifications",
            status=InternshipAssignment.STATUS_ACCEPTED,
        )
        old_user, old_tutor = _tutor(company, "api_notifications_old")
        new_user, new_tutor = _tutor(company, "api_notifications_new")
        assignment.company_tutor = old_user
        assignment.assignment_operational_state = InternshipAssignment.OPERATIONAL_ASSIGNED_TO_TUTOR
        assignment.save(update_fields=["company_tutor", "assignment_operational_state"])
        Notification.objects.create(
            recipient=old_user,
            type=NotificationType.READY_TO_COMPLETE,
            title="Ação antiga",
            message="Ação antiga",
            link=tutor_assignment_url(assignment),
            metadata=_assignment_identity(assignment),
        )
        director = User.objects.create_user(
            username="director_api_actions",
            email="director_api_actions@test.local",
            role="director",
            password="pass",
        )
        _director_scope(director, course)
        client = _client_for(company.user)

        assign_response = client.post(
            f"{ASSIGNMENTS_BASE}/{assignment.id}/assign-tutor/",
            {"company_tutor": new_tutor.id, "reason": "Substituição"},
            format="json",
        )
        assert _unread(new_user, NotificationType.TUTOR_REASSIGNED, assignment).count() == 1
        assert _unread(old_user, NotificationType.READY_TO_COMPLETE, assignment).count() == 0
        remove_response = client.post(
            f"{ASSIGNMENTS_BASE}/{assignment.id}/remove-tutor/",
            {"reason": "Tutor indisponível"},
            format="json",
        )

        assert assign_response.status_code == 200, assign_response.content
        assert remove_response.status_code == 200, remove_response.content
        assert _unread(new_user, NotificationType.TUTOR_REASSIGNED, assignment).count() == 0
        assert _unread(new_user, NotificationType.TUTOR_REMOVED, assignment).count() == 1
        assert _unread(company.user, NotificationType.ASSIGNMENT_NEEDS_REASSIGNMENT, assignment).count() == 1
        assert _unread(director, NotificationType.ASSIGNMENT_NEEDS_REASSIGNMENT, assignment).count() == 1

    def test_email_failure_does_not_break_assignment_tutor_actions(self):
        year = _school_year()
        course = _course("API10")
        company = _company("api_email_failure", school_year=year)
        assignment = _assignment(
            company,
            course,
            year,
            "api_email_failure",
            status=InternshipAssignment.STATUS_ACCEPTED,
        )
        tutor_user, tutor = _tutor(company, "api_email_failure")
        client = _client_for(company.user)

        with mock.patch(
            "users.services.notifications.send_transactional_email",
            side_effect=RuntimeError("smtp throttled"),
        ), self.assertLogs("users.services.notifications", level="WARNING"):
            assign_response = client.post(
                f"{ASSIGNMENTS_BASE}/{assignment.id}/assign-tutor/",
                {"company_tutor": tutor.id, "reason": "Atribuição"},
                format="json",
            )
            assigned_notification_count = _unread(
                tutor_user,
                NotificationType.TUTOR_ASSIGNED,
                assignment,
            ).count()
            remove_response = client.post(
                f"{ASSIGNMENTS_BASE}/{assignment.id}/remove-tutor/",
                {"reason": "Tutor indisponível"},
                format="json",
            )

        assert assign_response.status_code == 200, assign_response.content
        assert remove_response.status_code == 200, remove_response.content
        assignment.refresh_from_db()
        assert assignment.company_tutor_id is None
        assert assignment.assignment_operational_state == InternshipAssignment.OPERATIONAL_NEEDS_REASSIGNMENT
        assert assigned_notification_count == 1
        assert _unread(tutor_user, NotificationType.TUTOR_REMOVED, assignment).count() == 1
