from __future__ import annotations


def _value(obj_or_value, attr: str = "id"):
    return getattr(obj_or_value, attr, obj_or_value)


def student_notifications_url():
    return "/student/notifications"


def student_assignments_url():
    return "/student/assignments"


def student_daily_log_url():
    return "/student/daily-log"


def director_notifications_url():
    return "/director/notifications"


def director_assignment_url(assignment_or_id):
    return f"/director/assignments/{_value(assignment_or_id)}"


def director_assignment_daily_logs_url(assignment_or_id):
    return f"/director/daily-logs/assignments/{_value(assignment_or_id)}"


def director_pending_daily_logs_url(assignment_or_id):
    return f"{director_assignment_daily_logs_url(assignment_or_id)}?scope=pending_validation"


def director_pending_exceptions_url(assignment_or_id):
    return f"{director_assignment_daily_logs_url(assignment_or_id)}?scope=pending_exception"


def director_company_url(company_or_uuid):
    return f"/director/companies/{_value(company_or_uuid, 'uuid')}"


def director_offer_review_url(internship_or_id):
    return f"/director/offers/{_value(internship_or_id)}/review"


def super_director_notifications_url():
    return "/super-director/notifications"


def super_director_assignment_url(assignment_or_id):
    return f"/super-director/assignments/{_value(assignment_or_id)}"


def super_director_company_url(company_or_uuid):
    return f"/super-director/companies/{_value(company_or_uuid, 'uuid')}"


def super_director_applications_url():
    return "/super-director/applications"


def super_director_director_assignments_url():
    return "/super-director/director-assignments"


def company_notifications_url():
    return "/company/notifications"


def company_assignment_url(assignment_or_id):
    return f"/company/assignments/{_value(assignment_or_id)}"


def company_onboarding_url():
    return "/company/onboarding"


def company_dashboard_url():
    return "/company/dashboard"


def tutor_notifications_url():
    return "/tutor/notifications"


def tutor_assignment_url(assignment_or_id):
    return f"/tutor/assignments/{_value(assignment_or_id)}"


def tutor_dashboard_url():
    return "/tutor/dashboard"
