from datetime import timedelta

import pytest
from django.test import TestCase
from django.utils import timezone

from internships.models import (
    Internship,
    InternshipAssignment,
    InternshipDailyLog,
    InternshipDailyLogEntry,
    InternshipExpectedDayException,
    InternshipExpectedLogDay,
)
from internships.services.assignment_notifications import sync_assignment_notifications
from internships.services.operational_responsibility import (
    assign_tutor,
    deactivate_tutor_fallback,
    notify_assignment_orphaned,
    remove_tutor,
    sync_assignment_operational_state,
    transfer_tutor,
)
from users.models import (
    CompanyProfile,
    CompanyTutor,
    Course,
    CurricularYear,
    Notification,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupCourseDirectorAssignment,
    OperationalGroupMembership,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    User,
)
from users.services import notification_identities
from users.services.notification_targets import (
    company_assignment_url,
    director_assignment_url,
    director_pending_daily_logs_url,
    director_pending_exceptions_url,
    tutor_assignment_url,
)
from users.services.notification_types import NotificationType
from tests.helpers.director_scope import ensure_class_group


def _school_year():
    return SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )


def _course(code):
    return Course.objects.create(name=f"Curso {code}", code=code)


def _company(suffix, *, uses_tutors=True):
    user = User.objects.create_user(
        username=f"company_notif_{suffix}",
        email=f"company_notif_{suffix}@test.local",
        role="company",
        password="pass",
    )
    return CompanyProfile.objects.create(
        user=user,
        nif=f"4{abs(hash(suffix)) % 10**8:08d}"[:9],
        legal_name=f"Empresa {suffix}",
        company_email=user.email,
        contact_name="Contato",
        contact_email=f"contact_{suffix}@test.local",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
        uses_tutors=uses_tutors,
    )


def _tutor(company, suffix, *, is_active=True):
    user = User.objects.create_user(
        username=f"tutor_notif_{suffix}",
        email=f"tutor_notif_{suffix}@test.local",
        role="company_tutor",
        password="pass",
    )
    return user, CompanyTutor.objects.create(user=user, company=company, is_active=is_active)


def _assignment(company, course, year, suffix, *, status=InternshipAssignment.STATUS_ACCEPTED):
    student = User.objects.create_user(
        username=f"student_notif_{suffix}",
        email=f"student_notif_{suffix}@test.local",
        role="student",
        password="pass",
    )
    profile = StudentProfile.objects.create(user=student, course=course)
    class_scope_suffix = suffix[:-2] if suffix.endswith(("_a", "_b")) else suffix
    class_group = ensure_class_group(course, school_year=year, curricular_year=2, code=f"A{class_scope_suffix}")
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=year,
        course=course,
        class_group=class_group.code,
        class_group_ref=class_group,
        curricular_year=2,
    )
    internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=year,
        title=f"Estágio {suffix}",
        description="Descrição",
        slots=1,
        location="Unidade",
        status=Internship.STATUS_APPROVED,
        start_date=timezone.now().date() - timedelta(days=1),
        end_date=timezone.now().date() + timedelta(days=30),
    )
    return InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        status=status,
    )


def _director(course, suffix, *, supervisor=False):
    from tests.helpers.director_scope import (
        assign_director_to_course,
        assign_super_director_to_course,
    )

    role = "super_director" if supervisor else "director"
    user = User.objects.create_user(
        username=f"{role}_notif_{suffix}",
        email=f"{role}_notif_{suffix}@test.local",
        role=role,
        password="pass",
    )
    if supervisor:
        assign_super_director_to_course(
            user,
            course,
            group_name=f"Grupo {suffix} {role}",
        )
    else:
        active_year = SchoolYear.objects.filter(status=SchoolYear.STATUS_ACTIVE).order_by("-starts_on").first()
        assign_director_to_course(
            user,
            course,
            school_year=active_year,
            curricular_year=2,
            class_group_code=f"A{suffix}",
            group_name=f"Grupo {suffix} {role}",
        )
    return user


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


def _pending_daily_log_entry(assignment, *, suffix="entry"):
    daily_log = InternshipDailyLog.ensure_for_assignment(assignment)
    return InternshipDailyLogEntry.objects.create(
        daily_log=daily_log,
        assignment=assignment,
        entry_date=assignment.internship.start_date,
        hours=4,
        activities_summary=f"Atividades {suffix}",
        status=InternshipDailyLogEntry.STATUS_SUBMITTED,
    )


def _pending_expected_day_exception(assignment):
    daily_log = InternshipDailyLog.ensure_for_assignment(assignment)
    expected_day = InternshipExpectedLogDay.objects.create(
        assignment=assignment,
        daily_log=daily_log,
        expected_date=assignment.internship.start_date,
        expected_hours=4,
        source_weekday=assignment.internship.start_date.strftime("%a").lower()[:3],
    )
    return InternshipExpectedDayException.objects.create(
        expected_day=expected_day,
        exception_type=InternshipExpectedDayException.TYPE_NON_REQUIRED,
        reason_code=InternshipExpectedDayException.REASON_COMPANY,
        submitted_by=assignment.enrollment.student_profile.user,
        student_note="Dispensa comunicada pela empresa.",
    )


def _assert_informative_company_notification(notification):
    text = f"{notification.title} {notification.message}".lower()
    for forbidden in ("aprovar", "validar", "rever", "por validar", "para rever"):
        assert forbidden not in text


@pytest.mark.django_db
def test_assign_tutor_dedupes_and_clears_needs_reassignment_alerts():
    year = _school_year()
    course = _course("N01")
    company = _company("assign")
    director = _director(course, "assign")
    assignment = _assignment(company, course, year, "assign")
    _, tutor = _tutor(company, "assign")
    assignment.assignment_operational_state = InternshipAssignment.OPERATIONAL_NEEDS_REASSIGNMENT
    assignment.save(update_fields=["assignment_operational_state"])
    Notification.objects.create(
        recipient=company.user,
        type=NotificationType.ASSIGNMENT_NEEDS_REASSIGNMENT,
        title="Antigo alerta",
        message="Antigo alerta",
        link=company_assignment_url(assignment),
        metadata=_assignment_identity(assignment),
    )
    Notification.objects.create(
        recipient=director,
        type=NotificationType.ASSIGNMENT_NEEDS_REASSIGNMENT,
        title="Antigo alerta",
        message="Antigo alerta",
        link=director_assignment_url(assignment),
        metadata=_assignment_identity(assignment),
    )

    assignment = assign_tutor(assignment, tutor=tutor, actor=company.user)
    assignment = assign_tutor(assignment, tutor=tutor, actor=company.user)

    assert _unread(tutor.user, NotificationType.TUTOR_ASSIGNED, assignment).count() == 1
    assert _unread(company.user, NotificationType.ASSIGNMENT_NEEDS_REASSIGNMENT, assignment).count() == 0
    assert _unread(director, NotificationType.ASSIGNMENT_NEEDS_REASSIGNMENT, assignment).count() == 0


@pytest.mark.django_db
def test_transfer_tutor_notifies_new_old_and_cleans_old_actionable_notifications():
    year = _school_year()
    course = _course("N02")
    company = _company("transfer")
    assignment = _assignment(company, course, year, "transfer")
    old_user, old_tutor = _tutor(company, "transfer_old")
    new_user, new_tutor = _tutor(company, "transfer_new")
    assign_tutor(assignment, tutor=old_tutor, actor=company.user)
    Notification.objects.create(
        recipient=old_user,
        type=NotificationType.PENDING_DAILY_LOG_REVIEW,
        title="Sumário por rever",
        message="Sumário por rever",
        link=tutor_assignment_url(assignment),
        metadata=_assignment_identity(assignment),
    )

    transfer_tutor(assignment, new_tutor=new_tutor, actor=company.user)
    transfer_tutor(assignment, new_tutor=new_tutor, actor=company.user)

    assert _unread(new_user, NotificationType.TUTOR_REASSIGNED, assignment).count() == 1
    assert _unread(old_user, NotificationType.TUTOR_REASSIGNED, assignment).count() == 1
    assert _unread(old_user, NotificationType.PENDING_DAILY_LOG_REVIEW, assignment).count() == 0
    assert _unread(company.user, NotificationType.TUTOR_REASSIGNED, assignment).count() == 1


@pytest.mark.django_db
def test_remove_tutor_emits_needs_reassignment_to_company_and_scoped_directors():
    year = _school_year()
    course = _course("N03")
    company = _company("remove")
    director = _director(course, "remove")
    supervisor = _director(course, "remove_super", supervisor=True)
    assignment = _assignment(company, course, year, "remove")
    tutor_user, tutor = _tutor(company, "remove")
    assignment = assign_tutor(assignment, tutor=tutor, actor=company.user)
    Notification.objects.create(
        recipient=tutor_user,
        type=NotificationType.READY_TO_COMPLETE,
        title="Ação antiga",
        message="Ação antiga",
        link=tutor_assignment_url(assignment),
        metadata=_assignment_identity(assignment),
    )

    remove_tutor(assignment, actor=company.user, reason="Tutor indisponível")

    assignment.refresh_from_db()
    assert assignment.assignment_operational_state == InternshipAssignment.OPERATIONAL_NEEDS_REASSIGNMENT
    assert _unread(company.user, NotificationType.ASSIGNMENT_NEEDS_REASSIGNMENT, assignment).count() == 1
    assert _unread(director, NotificationType.ASSIGNMENT_NEEDS_REASSIGNMENT, assignment).count() == 1
    assert _unread(supervisor, NotificationType.ASSIGNMENT_NEEDS_REASSIGNMENT, assignment).count() == 1
    assert _unread(tutor_user, NotificationType.READY_TO_COMPLETE, assignment).count() == 0
    assert _unread(tutor_user, NotificationType.TUTOR_REMOVED, assignment).count() == 1


@pytest.mark.django_db
def test_deactivate_tutor_fallback_uses_aggregate_notifications_without_tutor_action():
    year = _school_year()
    course = _course("N04")
    company = _company("deactivate")
    director = _director(course, "deactivate")
    assignment_a = _assignment(company, course, year, "deactivate_a")
    assignment_b = _assignment(company, course, year, "deactivate_b")
    tutor_user, tutor = _tutor(company, "deactivate")
    assign_tutor(assignment_a, tutor=tutor, actor=company.user)
    assign_tutor(assignment_b, tutor=tutor, actor=company.user)

    affected = deactivate_tutor_fallback(tutor, actor=company.user)

    assert len(affected) == 2
    assignment_a.refresh_from_db()
    assignment_b.refresh_from_db()
    assert assignment_a.company_tutor_id is None
    assert assignment_b.company_tutor_id is None
    assert _unread(company.user, NotificationType.TUTOR_DEACTIVATED_FALLBACK).count() == 1
    assert _unread(director, NotificationType.TUTOR_DEACTIVATED_FALLBACK).count() == 1
    assert _unread(tutor_user, NotificationType.TUTOR_REMOVED).count() == 0
    assert _unread(tutor_user, NotificationType.TUTOR_ASSIGNED).count() == 0


@pytest.mark.django_db
def test_remove_tutor_does_not_create_needs_reassignment_when_tutors_disabled_or_closed():
    year = _school_year()
    course = _course("N05")
    disabled_company = _company("disabled", uses_tutors=False)
    disabled_assignment = _assignment(disabled_company, course, year, "disabled")
    _, disabled_tutor = _tutor(disabled_company, "disabled")
    InternshipAssignment.objects.filter(pk=disabled_assignment.pk).update(company_tutor=disabled_tutor.user)
    disabled_assignment.refresh_from_db()

    remove_tutor(disabled_assignment, actor=disabled_company.user, reason="Sem modelo de tutor")

    assert _unread(disabled_company.user, NotificationType.ASSIGNMENT_NEEDS_REASSIGNMENT, disabled_assignment).count() == 0

    company = _company("closed")
    closed_assignment = _assignment(
        company,
        course,
        year,
        "closed",
        status=InternshipAssignment.STATUS_COMPLETED,
    )
    _, closed_tutor = _tutor(company, "closed")
    assign_tutor(closed_assignment, tutor=closed_tutor, actor=company.user)

    remove_tutor(closed_assignment, actor=company.user, reason="Estágio concluído")

    assert _unread(company.user, NotificationType.ASSIGNMENT_NEEDS_REASSIGNMENT, closed_assignment).count() == 0


@pytest.mark.django_db
def test_orphaned_assignment_notifies_school_scope_without_notifying_invalid_tutor():
    year = _school_year()
    course = _course("N06")
    company = _company("orphan")
    other_company = _company("orphan_other")
    director = _director(course, "orphan")
    assignment = _assignment(company, course, year, "orphan")
    invalid_tutor_user, _ = _tutor(other_company, "orphan_foreign")
    InternshipAssignment.objects.filter(pk=assignment.pk).update(company_tutor=invalid_tutor_user)
    assignment.refresh_from_db()

    sync_assignment_operational_state(assignment)
    notify_assignment_orphaned(assignment, actor=company.user)

    assert assignment.assignment_operational_state == InternshipAssignment.OPERATIONAL_ORPHANED
    assert _unread(director, NotificationType.ASSIGNMENT_ORPHANED, assignment).count() == 1
    assert _unread(invalid_tutor_user, NotificationType.TUTOR_ASSIGNED, assignment).count() == 0
    assert _unread(invalid_tutor_user, NotificationType.ASSIGNMENT_ORPHANED, assignment).count() == 0


@pytest.mark.django_db
def test_pending_daily_log_with_operational_tutor_routes_action_to_tutor_and_fyi_to_company():
    year = _school_year()
    course = _course("N07")
    company = _company("daily_tutor", uses_tutors=True)
    director = _director(course, "daily_tutor")
    assignment = _assignment(company, course, year, "daily_tutor")
    tutor_user, tutor = _tutor(company, "daily_tutor")
    assignment = assign_tutor(assignment, tutor=tutor, actor=company.user)
    _pending_daily_log_entry(assignment)

    sync_assignment_notifications(assignment)

    tutor_note = _unread(tutor_user, NotificationType.PENDING_DAILY_LOG_REVIEW, assignment).get()
    assert tutor_note.link == tutor_assignment_url(assignment)
    assert tutor_note.metadata["notification_delivery"] == "actionable"
    assert "para rever" in tutor_note.message.lower()

    company_note = _unread(company.user, NotificationType.PENDING_DAILY_LOG_REVIEW, assignment).get()
    assert company_note.link == company_assignment_url(assignment)
    assert company_note.metadata["notification_delivery"] == "fyi"
    _assert_informative_company_notification(company_note)
    assert "acompanhamento" in company_note.message.lower()

    director_note = _unread(director, NotificationType.PENDING_DAILY_LOG_REVIEW, assignment).get()
    assert director_note.link == director_pending_daily_logs_url(assignment)
    assert director_note.metadata["notification_delivery"] == "supervision"
    assert "supervisão" in director_note.title.lower()
    assert "para rever" not in director_note.message.lower()


@pytest.mark.django_db
def test_pending_daily_log_without_tutor_routes_action_to_director_and_only_fyi_to_company():
    year = _school_year()
    course = _course("N08")
    company = _company("daily_no_tutor", uses_tutors=False)
    director = _director(course, "daily_no_tutor")
    assignment = _assignment(company, course, year, "daily_no_tutor")
    _pending_daily_log_entry(assignment)

    sync_assignment_notifications(assignment)

    director_note = _unread(director, NotificationType.PENDING_DAILY_LOG_REVIEW, assignment).get()
    assert director_note.link == director_pending_daily_logs_url(assignment)
    assert director_note.metadata["notification_delivery"] == "actionable"
    assert "para rever" in director_note.message.lower()

    company_note = _unread(company.user, NotificationType.PENDING_DAILY_LOG_REVIEW, assignment).get()
    assert company_note.link == company_assignment_url(assignment)
    assert company_note.metadata["notification_delivery"] == "fyi"
    _assert_informative_company_notification(company_note)
    assert "acompanhamento" in company_note.message.lower()


@pytest.mark.django_db
def test_pending_exception_with_tutor_keeps_company_notification_informative():
    year = _school_year()
    course = _course("N09")
    company = _company("exception_tutor", uses_tutors=True)
    director = _director(course, "exception_tutor")
    assignment = _assignment(company, course, year, "exception_tutor")
    tutor_user, tutor = _tutor(company, "exception_tutor")
    assignment = assign_tutor(assignment, tutor=tutor, actor=company.user)
    _pending_expected_day_exception(assignment)

    sync_assignment_notifications(assignment)

    tutor_note = _unread(tutor_user, NotificationType.PENDING_EXCEPTION, assignment).get()
    assert tutor_note.link == tutor_assignment_url(assignment)
    assert tutor_note.metadata["notification_delivery"] == "actionable"
    assert "pendente" in tutor_note.message.lower()

    company_note = _unread(company.user, NotificationType.PENDING_EXCEPTION, assignment).get()
    assert company_note.link == company_assignment_url(assignment)
    assert company_note.metadata["notification_delivery"] == "fyi"
    _assert_informative_company_notification(company_note)
    assert "foi comunicada uma exceção" in company_note.message.lower()

    director_note = _unread(director, NotificationType.PENDING_EXCEPTION, assignment).get()
    assert director_note.link == director_pending_exceptions_url(assignment)
    assert director_note.metadata["notification_delivery"] == "supervision"
    assert "supervisão" in director_note.title.lower()


class OperationalResponsibilityNotificationTests(TestCase):
    def test_assign_tutor_dedupes_and_clears_needs_reassignment_alerts(self):
        test_assign_tutor_dedupes_and_clears_needs_reassignment_alerts()

    def test_transfer_tutor_notifies_new_old_and_cleans_old_actionable_notifications(self):
        test_transfer_tutor_notifies_new_old_and_cleans_old_actionable_notifications()

    def test_remove_tutor_emits_needs_reassignment_to_company_and_scoped_directors(self):
        test_remove_tutor_emits_needs_reassignment_to_company_and_scoped_directors()

    def test_deactivate_tutor_fallback_uses_aggregate_notifications_without_tutor_action(self):
        test_deactivate_tutor_fallback_uses_aggregate_notifications_without_tutor_action()

    def test_remove_tutor_does_not_create_needs_reassignment_when_tutors_disabled_or_closed(self):
        test_remove_tutor_does_not_create_needs_reassignment_when_tutors_disabled_or_closed()

    def test_orphaned_assignment_notifies_school_scope_without_notifying_invalid_tutor(self):
        test_orphaned_assignment_notifies_school_scope_without_notifying_invalid_tutor()

    def test_pending_daily_log_with_operational_tutor_routes_action_to_tutor_and_fyi_to_company(self):
        test_pending_daily_log_with_operational_tutor_routes_action_to_tutor_and_fyi_to_company()

    def test_pending_daily_log_without_tutor_routes_action_to_director_and_only_fyi_to_company(self):
        test_pending_daily_log_without_tutor_routes_action_to_director_and_only_fyi_to_company()

    def test_pending_exception_with_tutor_keeps_company_notification_informative(self):
        test_pending_exception_with_tutor_keeps_company_notification_informative()
