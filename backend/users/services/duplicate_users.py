"""Conservative duplicate-user classification and assisted merge tooling.

This module prepares the final ``User.email`` uniqueness migration without
guessing across ambiguous identities. It only auto-merges when there is a clear
survivor and the losing rows are shells or can be reassigned without hitting
conflicting one-to-one / unique relations.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone as dt_timezone
from typing import Any

from django.contrib.auth import get_user_model
from django.db import transaction

from internships.models import (
    CandidateApplication,
    InternshipDailyLog,
    InternshipDailyLogEntry,
    InternshipDailyLogEvidence,
    InternshipDailyLogReminder,
    InternshipAssignment,
    TimesheetEntry,
)
from users.models import (
    CompanyProfile,
    DirectorProfile,
    DomainEvent,
    Invitation,
    Invite,
    LoginEvent,
    Notification,
    OperationalGroupMembership,
    PasswordResetAudit,
    PasswordResetToken,
    RoleChangeLog,
    SchoolResponsibility,
    StudentProfile,
    TechnicianCourse,
)
from users.services.email_identity import normalize_email, users_for_email


CLASSIFICATION_SAFE_MERGE = "safe_merge_candidate"
CLASSIFICATION_SHELL = "shell_or_unused_duplicate"
CLASSIFICATION_MANUAL = "manual_review_required"
CLASSIFICATION_BLOCKED = "blocked_conflict"

TOMBSTONE_EMAIL_DOMAIN = "dedupe.invalid"


@dataclass
class DuplicateUserSummary:
    user_id: int
    username: str
    role: str
    email: str
    is_active: bool
    last_login: Any
    has_usable_password: bool
    student_profile: bool
    director_profile: bool
    company_profile: bool
    school_responsibility_count: int
    operational_group_membership_count: int
    technician_course_count: int
    notification_count: int
    login_event_count: int
    successful_login_count: int
    password_reset_token_count: int
    invitations_created_count: int
    invites_created_count: int
    invites_accepted_count: int
    student_enrollment_count: int
    assignment_count: int
    accepted_assignment_count: int
    candidate_application_count: int
    daily_log_count: int
    expected_day_count: int
    reminder_count: int
    company_internship_count: int
    company_scope_count: int
    reviewed_daily_log_entry_count: int
    evidence_upload_count: int
    timesheet_student_count: int
    timesheet_audit_count: int
    domain_event_actor_count: int
    role_change_count: int
    core_profile_count: int
    meaningful_relation_count: int
    shell: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DuplicateEmailClassification:
    email: str
    category: str
    users: list[DuplicateUserSummary]
    suggested_survivor_id: int | None
    rationale: list[str] = field(default_factory=list)
    blockers: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "email": self.email,
            "category": self.category,
            "users": [user.to_dict() for user in self.users],
            "suggested_survivor_id": self.suggested_survivor_id,
            "rationale": list(self.rationale),
            "blockers": list(self.blockers),
        }


@dataclass
class DuplicateMergePlan:
    email: str
    classification: DuplicateEmailClassification
    survivor_id: int | None
    loser_ids: list[int]
    can_apply: bool
    reassignment_counts: dict[str, int] = field(default_factory=dict)
    blockers: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    tombstone_emails: dict[int, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "email": self.email,
            "classification": self.classification.to_dict(),
            "survivor_id": self.survivor_id,
            "loser_ids": list(self.loser_ids),
            "can_apply": self.can_apply,
            "reassignment_counts": dict(self.reassignment_counts),
            "blockers": list(self.blockers),
            "notes": list(self.notes),
            "tombstone_emails": dict(self.tombstone_emails),
        }


def _user_summaries(email: str) -> list[DuplicateUserSummary]:
    user_model = get_user_model()
    users = list(
        user_model.objects.filter(email__iexact=normalize_email(email)).order_by("id")
    )
    summaries: list[DuplicateUserSummary] = []

    for user in users:
        student_profile = hasattr(user, "student_profile")
        director_profile = hasattr(user, "director_profile")
        company_profile = hasattr(user, "company_profile")

        student_enrollment_count = (
            user.student_profile.enrollments.count() if student_profile else 0
        )
        assignment_qs = InternshipAssignment.objects.filter(
            enrollment__student_profile__user=user
        )
        accepted_assignment_count = assignment_qs.filter(
            status=InternshipAssignment.STATUS_ACCEPTED
        ).count()
        assignment_count = assignment_qs.count()
        daily_log_count = InternshipDailyLog.objects.filter(student=user).count()
        expected_day_count = InternshipDailyLogReminder.objects.filter(student=user).count()
        reminder_count = InternshipDailyLogReminder.objects.filter(student=user).count()
        candidate_application_count = CandidateApplication.objects.filter(student=user).count()
        company_internship_count = (
            user.company_profile.internships.count() if company_profile else 0
        )
        company_scope_count = (
            user.company_profile.company_course_scopes.count()
            + user.company_profile.school_year_activations.count()
            if company_profile
            else 0
        )
        reviewed_daily_log_entry_count = InternshipDailyLogEntry.objects.filter(
            reviewed_by=user
        ).count()
        evidence_upload_count = InternshipDailyLogEvidence.objects.filter(
            uploaded_by=user
        ).count()
        timesheet_student_count = TimesheetEntry.objects.filter(student=user).count()
        timesheet_audit_count = TimesheetEntry.objects.filter(
            approved_by=user
        ).count() + TimesheetEntry.objects.filter(created_by=user).count() + TimesheetEntry.objects.filter(
            updated_by=user
        ).count()
        login_event_count = LoginEvent.objects.filter(user=user).count()
        successful_login_count = LoginEvent.objects.filter(user=user, success=True).count()
        school_responsibility_count = SchoolResponsibility.objects.filter(user=user).count()
        operational_group_membership_count = OperationalGroupMembership.objects.filter(
            user=user
        ).count()
        technician_course_count = TechnicianCourse.objects.filter(technician=user).count()
        notification_count = Notification.objects.filter(recipient=user).count()
        password_reset_token_count = PasswordResetToken.objects.filter(user=user).count()
        invitations_created_count = Invitation.objects.filter(created_by=user).count()
        invites_created_count = Invite.objects.filter(created_by=user).count()
        invites_accepted_count = Invite.objects.filter(accepted_by=user).count()
        domain_event_actor_count = DomainEvent.objects.filter(actor=user).count()
        role_change_count = RoleChangeLog.objects.filter(user=user).count() + RoleChangeLog.objects.filter(
            changed_by=user
        ).count()

        core_profile_count = sum(
            1 for flag in (student_profile, director_profile, company_profile) if flag
        )
        meaningful_relation_count = sum(
            [
                core_profile_count,
                school_responsibility_count,
                operational_group_membership_count,
                technician_course_count,
                student_enrollment_count,
                assignment_count,
                accepted_assignment_count,
                candidate_application_count,
                daily_log_count,
                company_internship_count,
                company_scope_count,
                reviewed_daily_log_entry_count,
                evidence_upload_count,
                timesheet_student_count,
                timesheet_audit_count,
                notification_count,
                successful_login_count,
                password_reset_token_count,
                invites_created_count,
                invites_accepted_count,
                domain_event_actor_count,
                role_change_count,
            ]
        )
        shell = (
            core_profile_count == 0
            and meaningful_relation_count == 0
            and not user.last_login
            and not user.has_usable_password()
            and not user.is_active
        )

        summaries.append(
            DuplicateUserSummary(
                user_id=user.id,
                username=user.username,
                role=user.role,
                email=user.email,
                is_active=user.is_active,
                last_login=user.last_login,
                has_usable_password=user.has_usable_password(),
                student_profile=student_profile,
                director_profile=director_profile,
                company_profile=company_profile,
                school_responsibility_count=school_responsibility_count,
                operational_group_membership_count=operational_group_membership_count,
                technician_course_count=technician_course_count,
                notification_count=notification_count,
                login_event_count=login_event_count,
                successful_login_count=successful_login_count,
                password_reset_token_count=password_reset_token_count,
                invitations_created_count=invitations_created_count,
                invites_created_count=invites_created_count,
                invites_accepted_count=invites_accepted_count,
                student_enrollment_count=student_enrollment_count,
                assignment_count=assignment_count,
                accepted_assignment_count=accepted_assignment_count,
                candidate_application_count=candidate_application_count,
                daily_log_count=daily_log_count,
                expected_day_count=expected_day_count,
                reminder_count=reminder_count,
                company_internship_count=company_internship_count,
                company_scope_count=company_scope_count,
                reviewed_daily_log_entry_count=reviewed_daily_log_entry_count,
                evidence_upload_count=evidence_upload_count,
                timesheet_student_count=timesheet_student_count,
                timesheet_audit_count=timesheet_audit_count,
                domain_event_actor_count=domain_event_actor_count,
                role_change_count=role_change_count,
                core_profile_count=core_profile_count,
                meaningful_relation_count=meaningful_relation_count,
                shell=shell,
            )
        )

    return summaries


def _survivor_sort_key(summary: DuplicateUserSummary):
    last_login_ts = summary.last_login or datetime.min.replace(tzinfo=dt_timezone.utc)
    return (
        summary.accepted_assignment_count,
        summary.daily_log_count,
        summary.company_internship_count,
        summary.student_enrollment_count,
        summary.core_profile_count,
        summary.school_responsibility_count + summary.operational_group_membership_count,
        summary.successful_login_count,
        int(summary.has_usable_password),
        int(summary.is_active),
        last_login_ts,
        -summary.user_id,
    )


def _choose_survivor(summaries: list[DuplicateUserSummary]) -> int | None:
    if not summaries:
        return None
    ordered = sorted(summaries, key=_survivor_sort_key, reverse=True)
    if len(ordered) == 1:
        return ordered[0].user_id
    if _survivor_sort_key(ordered[0]) == _survivor_sort_key(ordered[1]):
        return None
    return ordered[0].user_id


def classify_duplicate_email(email: str) -> DuplicateEmailClassification:
    normalized = normalize_email(email)
    summaries = _user_summaries(normalized)
    rationale: list[str] = []
    blockers: list[str] = []
    survivor_id = _choose_survivor(summaries)

    meaningful = [summary for summary in summaries if summary.meaningful_relation_count > 0]
    shells = [summary for summary in summaries if summary.shell]
    core_meaningful = [
        summary
        for summary in summaries
        if (
            summary.core_profile_count > 0
            or summary.student_enrollment_count > 0
            or summary.assignment_count > 0
            or summary.accepted_assignment_count > 0
            or summary.daily_log_count > 0
            or summary.candidate_application_count > 0
            or summary.company_internship_count > 0
            or summary.company_scope_count > 0
            or summary.school_responsibility_count > 0
            or summary.operational_group_membership_count > 0
            or summary.technician_course_count > 0
        )
    ]
    auth_non_shells = [
        summary
        for summary in summaries
        if (
            summary.is_active
            or bool(summary.last_login)
            or summary.successful_login_count > 0
            or summary.password_reset_token_count > 0
        )
    ]

    if len(summaries) < 2:
        return DuplicateEmailClassification(
            email=normalized,
            category=CLASSIFICATION_MANUAL,
            users=summaries,
            suggested_survivor_id=survivor_id,
            rationale=["No duplicate set found for the provided email."],
            blockers=[],
        )

    if sum(1 for summary in summaries if summary.student_profile) > 1:
        blockers.append("More than one duplicate row has a StudentProfile.")
    if sum(1 for summary in summaries if summary.company_profile) > 1:
        blockers.append("More than one duplicate row has a CompanyProfile.")
    if sum(1 for summary in summaries if summary.director_profile) > 1:
        blockers.append("More than one duplicate row has a DirectorProfile.")
    if len({summary.role for summary in meaningful if summary.core_profile_count > 0}) > 1 and len(meaningful) > 1:
        blockers.append("Meaningful duplicate rows span conflicting runtime roles.")

    if blockers:
        rationale.append("Duplicate set has conflicting core profiles or operational identities.")
        return DuplicateEmailClassification(
            email=normalized,
            category=CLASSIFICATION_BLOCKED,
            users=summaries,
            suggested_survivor_id=survivor_id,
            rationale=rationale,
            blockers=blockers,
        )

    if survivor_id is None:
        rationale.append("No deterministic survivor could be selected from current activity signals.")
        return DuplicateEmailClassification(
            email=normalized,
            category=CLASSIFICATION_MANUAL,
            users=summaries,
            suggested_survivor_id=None,
            rationale=rationale,
            blockers=[],
        )

    if len(shells) == len(summaries) - 1:
        rationale.append("All losing rows are effectively empty shells or unused duplicates.")
        return DuplicateEmailClassification(
            email=normalized,
            category=CLASSIFICATION_SHELL,
            users=summaries,
            suggested_survivor_id=survivor_id,
            rationale=rationale,
            blockers=[],
        )

    core_meaningful_without_survivor = [
        summary for summary in core_meaningful if summary.user_id != survivor_id
    ]
    if not core_meaningful and len(auth_non_shells) > 1:
        rationale.append("Multiple duplicate rows still look like viable login identities.")
        return DuplicateEmailClassification(
            email=normalized,
            category=CLASSIFICATION_MANUAL,
            users=summaries,
            suggested_survivor_id=survivor_id,
            rationale=rationale,
            blockers=[],
        )
    if not core_meaningful_without_survivor:
        rationale.append("Exactly one row carries the core operational identity; losing rows are lightweight.")
        return DuplicateEmailClassification(
            email=normalized,
            category=CLASSIFICATION_SAFE_MERGE,
            users=summaries,
            suggested_survivor_id=survivor_id,
            rationale=rationale,
            blockers=[],
        )

    rationale.append("More than one duplicate row has meaningful signals; manual review remains required.")
    return DuplicateEmailClassification(
        email=normalized,
        category=CLASSIFICATION_MANUAL,
        users=summaries,
        suggested_survivor_id=survivor_id,
        rationale=rationale,
        blockers=[],
    )


def _tombstone_email(user_id: int, original_email: str) -> str:
    normalized = normalize_email(original_email)
    local, _, domain = normalized.partition("@")
    safe_local = local.replace("+", "-plus-").replace(".", "-")
    safe_domain = domain.replace(".", "-")
    return f"merged-user-{user_id}-{safe_local}-at-{safe_domain}@{TOMBSTONE_EMAIL_DOMAIN}"


def _build_merge_plan_for_loser(survivor, loser) -> tuple[dict[str, int], list[str], str]:
    counts: dict[str, int] = {}
    blockers: list[str] = []

    if hasattr(loser, "student_profile"):
        if hasattr(survivor, "student_profile"):
            blockers.append(f"loser {loser.id} and survivor {survivor.id} both have StudentProfile")
        else:
            counts["student_profile"] = 1
    if hasattr(loser, "company_profile"):
        if hasattr(survivor, "company_profile"):
            blockers.append(f"loser {loser.id} and survivor {survivor.id} both have CompanyProfile")
        else:
            counts["company_profile"] = 1
    if hasattr(loser, "director_profile"):
        if hasattr(survivor, "director_profile"):
            blockers.append(f"loser {loser.id} and survivor {survivor.id} both have DirectorProfile")
        else:
            counts["director_profile"] = 1

    duplicate_school_responsibilities = SchoolResponsibility.objects.filter(
        user=loser,
        responsibility__in=SchoolResponsibility.objects.filter(user=survivor).values_list(
            "responsibility", flat=True
        ),
    )
    if duplicate_school_responsibilities.exists():
        blockers.append(f"duplicate school responsibilities on loser {loser.id}")
    else:
        counts["school_responsibilities"] = SchoolResponsibility.objects.filter(user=loser).count()

    duplicate_memberships = OperationalGroupMembership.objects.filter(
        user=loser
    ).filter(
        group_id__in=OperationalGroupMembership.objects.filter(user=survivor).values_list("group_id", flat=True),
        role_in_group__in=OperationalGroupMembership.objects.filter(user=survivor).values_list(
            "role_in_group", flat=True
        ),
    )
    if duplicate_memberships.exists():
        blockers.append(f"duplicate operational memberships on loser {loser.id}")
    else:
        counts["operational_group_memberships"] = OperationalGroupMembership.objects.filter(user=loser).count()

    duplicate_technician_courses = TechnicianCourse.objects.filter(
        technician=loser
    ).filter(
        course_id__in=TechnicianCourse.objects.filter(technician=survivor).values_list("course_id", flat=True),
        school_year_id__in=TechnicianCourse.objects.filter(technician=survivor).values_list(
            "school_year_id", flat=True
        ),
    )
    if duplicate_technician_courses.exists():
        blockers.append(f"duplicate technician course scope on loser {loser.id}")
    else:
        counts["technician_courses"] = TechnicianCourse.objects.filter(technician=loser).count()

    counts["candidate_applications"] = CandidateApplication.objects.filter(student=loser).count()
    counts["daily_logs_student"] = InternshipDailyLog.objects.filter(student=loser).count()
    counts["daily_logs_director"] = InternshipDailyLog.objects.filter(director=loser).count()
    counts["daily_log_entries_reviewed"] = InternshipDailyLogEntry.objects.filter(reviewed_by=loser).count()
    counts["daily_log_evidence_uploaded"] = InternshipDailyLogEvidence.objects.filter(uploaded_by=loser).count()
    counts["daily_log_reminders"] = InternshipDailyLogReminder.objects.filter(student=loser).count()
    counts["timesheet_student"] = TimesheetEntry.objects.filter(student=loser).count()
    counts["timesheet_audit"] = (
        TimesheetEntry.objects.filter(approved_by=loser).count()
        + TimesheetEntry.objects.filter(created_by=loser).count()
        + TimesheetEntry.objects.filter(updated_by=loser).count()
    )
    counts["assignment_actor_refs"] = (
        InternshipAssignment.objects.filter(proposed_by=loser).count()
        + InternshipAssignment.objects.filter(company_evaluated_by=loser).count()
    )
    counts["notifications"] = Notification.objects.filter(recipient=loser).count()
    counts["password_reset_tokens"] = PasswordResetToken.objects.filter(user=loser).count()
    counts["password_reset_audits"] = PasswordResetAudit.objects.filter(user=loser).count()
    counts["login_events"] = LoginEvent.objects.filter(user=loser).count()
    counts["invitations_created"] = Invitation.objects.filter(created_by=loser).count()
    counts["invites_created"] = Invite.objects.filter(created_by=loser).count()
    counts["invites_accepted"] = Invite.objects.filter(accepted_by=loser).count()
    counts["role_change_logs"] = (
        RoleChangeLog.objects.filter(user=loser).count()
        + RoleChangeLog.objects.filter(changed_by=loser).count()
    )
    counts["domain_events"] = DomainEvent.objects.filter(actor=loser).count()

    return counts, blockers, _tombstone_email(loser.id, loser.email)


def build_duplicate_merge_plan(email: str, *, survivor_id: int | None = None) -> DuplicateMergePlan:
    classification = classify_duplicate_email(email)
    normalized = classification.email
    users = list(users_for_email(normalized))
    chosen_survivor_id = survivor_id or classification.suggested_survivor_id
    if chosen_survivor_id is None:
        return DuplicateMergePlan(
            email=normalized,
            classification=classification,
            survivor_id=None,
            loser_ids=[],
            can_apply=False,
            blockers=list(classification.blockers) or ["No safe survivor selected."],
            notes=list(classification.rationale),
        )

    survivor = next((user for user in users if user.id == chosen_survivor_id), None)
    if survivor is None:
        return DuplicateMergePlan(
            email=normalized,
            classification=classification,
            survivor_id=None,
            loser_ids=[],
            can_apply=False,
            blockers=["Selected survivor does not belong to the duplicate set."],
            notes=list(classification.rationale),
        )

    loser_ids: list[int] = []
    reassignment_counts: dict[str, int] = {}
    blockers = list(classification.blockers)
    notes = list(classification.rationale)
    tombstone_emails: dict[int, str] = {}

    for loser in users:
        if loser.id == survivor.id:
            continue
        loser_ids.append(loser.id)
        loser_counts, loser_blockers, tombstone_email = _build_merge_plan_for_loser(
            survivor, loser
        )
        tombstone_emails[loser.id] = tombstone_email
        for key, value in loser_counts.items():
            reassignment_counts[key] = reassignment_counts.get(key, 0) + value
        blockers.extend(loser_blockers)

    safe_category = classification.category in {CLASSIFICATION_SAFE_MERGE, CLASSIFICATION_SHELL}
    can_apply = safe_category and not blockers and bool(loser_ids)
    if can_apply:
        notes.append("Merge plan is auto-applicable under current conservative rules.")
    else:
        notes.append("Merge plan requires manual review or conflict resolution before apply.")

    return DuplicateMergePlan(
        email=normalized,
        classification=classification,
        survivor_id=survivor.id,
        loser_ids=loser_ids,
        can_apply=can_apply,
        reassignment_counts=reassignment_counts,
        blockers=blockers,
        notes=notes,
        tombstone_emails=tombstone_emails,
    )


def apply_duplicate_merge_plan(plan: DuplicateMergePlan) -> DuplicateMergePlan:
    if not plan.can_apply or plan.survivor_id is None:
        raise ValueError("Merge plan is not safe to apply.")

    user_model = get_user_model()
    with transaction.atomic():
        survivor = user_model.objects.select_for_update().get(pk=plan.survivor_id)
        losers = list(
            user_model.objects.select_for_update()
            .filter(pk__in=plan.loser_ids)
            .order_by("id")
        )

        for loser in losers:
            if hasattr(loser, "student_profile") and not hasattr(survivor, "student_profile"):
                StudentProfile.objects.filter(user=loser).update(user=survivor)
            if hasattr(loser, "director_profile") and not hasattr(survivor, "director_profile"):
                DirectorProfile.objects.filter(user=loser).update(user=survivor)
            if hasattr(loser, "company_profile") and not hasattr(survivor, "company_profile"):
                CompanyProfile.objects.filter(user=loser).update(user=survivor)

            SchoolResponsibility.objects.filter(user=loser).update(user=survivor)
            OperationalGroupMembership.objects.filter(user=loser).update(user=survivor)
            TechnicianCourse.objects.filter(technician=loser).update(technician=survivor)

            CandidateApplication.objects.filter(student=loser).update(student=survivor)
            InternshipDailyLog.objects.filter(student=loser).update(student=survivor)
            InternshipDailyLog.objects.filter(director=loser).update(director=survivor)
            InternshipDailyLogEntry.objects.filter(reviewed_by=loser).update(reviewed_by=survivor)
            InternshipDailyLogEvidence.objects.filter(uploaded_by=loser).update(uploaded_by=survivor)
            InternshipDailyLogReminder.objects.filter(student=loser).update(student=survivor)

            TimesheetEntry.objects.filter(student=loser).update(student=survivor)
            TimesheetEntry.objects.filter(approved_by=loser).update(approved_by=survivor)
            TimesheetEntry.objects.filter(created_by=loser).update(created_by=survivor)
            TimesheetEntry.objects.filter(updated_by=loser).update(updated_by=survivor)
            InternshipAssignment.objects.filter(proposed_by=loser).update(proposed_by=survivor)
            InternshipAssignment.objects.filter(company_evaluated_by=loser).update(
                company_evaluated_by=survivor
            )

            Notification.objects.filter(recipient=loser).update(recipient=survivor)
            PasswordResetToken.objects.filter(user=loser).update(user=survivor)
            PasswordResetAudit.objects.filter(user=loser).update(user=survivor)
            PasswordResetAudit.objects.filter(triggered_by=loser).update(triggered_by=survivor)
            LoginEvent.objects.filter(user=loser).update(user=survivor)
            Invitation.objects.filter(created_by=loser).update(created_by=survivor)
            Invite.objects.filter(created_by=loser).update(created_by=survivor)
            Invite.objects.filter(accepted_by=loser).update(accepted_by=survivor)
            RoleChangeLog.objects.filter(user=loser).update(user=survivor)
            RoleChangeLog.objects.filter(changed_by=loser).update(changed_by=survivor)
            DomainEvent.objects.filter(actor=loser).update(actor=survivor)

            loser.email = plan.tombstone_emails[loser.id]
            loser.is_active = False
            loser.set_unusable_password()
            loser.save(update_fields=["email", "is_active", "password"])

    return build_duplicate_merge_plan(plan.email, survivor_id=plan.survivor_id)
