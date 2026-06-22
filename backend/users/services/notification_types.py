from __future__ import annotations


class NotificationType:
    MISSING_DAILY_LOGS = "missing_daily_logs"
    PENDING_DAILY_LOG_REVIEW = "pending_daily_log_review"
    PENDING_EXCEPTION = "pending_exception"
    REQUIRED_DOCUMENT_MISSING = "required_document_missing"
    READY_TO_COMPLETE = "ready_to_complete"

    INTERNSHIP_DAILY_LOG_MISSING = "internship_daily_log_missing"
    INTERNSHIP_DAILY_LOG_ESCALATION = "internship_daily_log_escalation"
    DAILY_LOG_REJECTED = "daily_log_rejected"
    EXCEPTION_REJECTED = "exception_rejected"
    EXPECTED_DAY_EXCEPTION_APPROVED = "expected_day_exception_approved"
    COMPENSATION_APPROVED = "compensation_approved"
    EXTRAORDINARY_ENTRY_APPROVED = "extraordinary_entry_approved"
    FINAL_EVALUATION_PENDING = "final_evaluation_pending"

    PROPOSAL_RECEIVED = "proposal_received"
    PROPOSAL_CREATED = "proposal_created"
    PROPOSAL_ACCEPTED = "proposal_accepted"
    PROPOSAL_DECLINED = "proposal_declined"
    ASSIGNMENT_CANCELLED = "assignment_cancelled"
    ASSIGNMENT_CLOSED_EARLY = "assignment_closed_early"
    ASSIGNMENT_COMPLETED = "assignment_completed"
    ASSIGNMENT_INTERRUPTION_REQUESTED = "assignment_interruption_requested"
    ASSIGNMENT_INTERRUPTION_REJECTED = "assignment_interruption_rejected"
    COMPANY_EVALUATION_SUBMITTED = "company_evaluation_submitted"
    TUTOR_ASSIGNED = "tutor_assigned"
    TUTOR_REASSIGNED = "tutor_reassigned"
    TUTOR_REMOVED = "tutor_removed"
    ASSIGNMENT_NEEDS_REASSIGNMENT = "assignment_needs_reassignment"
    TUTOR_DEACTIVATED_FALLBACK = "tutor_deactivated_fallback"
    ASSIGNMENT_ORPHANED = "assignment_orphaned"
    FINAL_EVALUATION_SUBMITTED_BY_TUTOR = "final_evaluation_submitted_by_tutor"

    COMPANY_REGISTERED_PENDING = "company_registered_pending"
    COMPANY_INVITE_SIGNUP_PENDING = "company_invite_signup_pending"
    COMPANY_ONBOARDING_SUBMITTED_TO_DC = "company_onboarding_submitted_to_dc"
    DIRECTOR_ONBOARDING_INTEREST_SUBMITTED = "director_onboarding_interest_submitted"
    COMPANY_ACTIVATED = "company_activated"
    COMPANY_APPROVED_ACCOUNT = "company_approved_account"
    COMPANY_REJECTED_ACCOUNT = "company_rejected_account"
    COMPANY_MANUAL_CREATED_PENDING_REVIEW = "company_manual_created_pending_review"
    COMPANY_COURSE_ASSOCIATION_REQUESTED = "company_course_association_requested"
    COMPANY_APPROVED_FOR_COURSE = "company_approved_for_course"
    COMPANY_ASSOCIATION_REJECTED = "company_association_rejected"


ASSIGNMENT_OPERATIONAL_TYPES = (
    NotificationType.MISSING_DAILY_LOGS,
    NotificationType.INTERNSHIP_DAILY_LOG_MISSING,
    NotificationType.PENDING_DAILY_LOG_REVIEW,
    NotificationType.PENDING_EXCEPTION,
    NotificationType.REQUIRED_DOCUMENT_MISSING,
    NotificationType.READY_TO_COMPLETE,
)
