from types import SimpleNamespace
from uuid import UUID

from users.services import notification_targets as targets


def test_static_notification_targets():
    assert targets.student_notifications_url() == "/student/notifications"
    assert targets.student_assignments_url() == "/student/assignments"
    assert targets.student_daily_log_url() == "/student/daily-log"
    assert targets.director_notifications_url() == "/director/notifications"
    assert targets.super_director_notifications_url() == "/super-director/notifications"
    assert targets.super_director_applications_url() == "/super-director/applications"
    assert targets.super_director_director_assignments_url() == "/super-director/director-assignments"
    assert targets.company_notifications_url() == "/company/notifications"
    assert targets.company_onboarding_url() == "/company/onboarding"
    assert targets.company_dashboard_url() == "/company/dashboard"


def test_assignment_targets_accept_objects_and_ids_without_double_slashes():
    assignment = SimpleNamespace(id=42)

    urls = [
        targets.director_assignment_url(assignment),
        targets.director_assignment_url(42),
        targets.director_assignment_daily_logs_url(assignment),
        targets.director_assignment_daily_logs_url(42),
        targets.super_director_assignment_url(assignment),
        targets.super_director_assignment_url(42),
        targets.company_assignment_url(assignment),
        targets.company_assignment_url(42),
    ]

    assert urls == [
        "/director/assignments/42",
        "/director/assignments/42",
        "/director/daily-logs/assignments/42",
        "/director/daily-logs/assignments/42",
        "/super-director/assignments/42",
        "/super-director/assignments/42",
        "/company/assignments/42",
        "/company/assignments/42",
    ]
    assert all("//" not in url for url in urls)


def test_company_targets_accept_objects_and_uuids_without_double_slashes():
    company_uuid = UUID("12345678-1234-5678-1234-567812345678")
    company = SimpleNamespace(uuid=company_uuid)

    urls = [
        targets.director_company_url(company),
        targets.director_company_url(company_uuid),
        targets.super_director_company_url(company),
        targets.super_director_company_url(company_uuid),
    ]

    assert urls == [
        f"/director/companies/{company_uuid}",
        f"/director/companies/{company_uuid}",
        f"/super-director/companies/{company_uuid}",
        f"/super-director/companies/{company_uuid}",
    ]
    assert all("//" not in url for url in urls)


def test_offer_review_target_accepts_object_and_id():
    internship = SimpleNamespace(id=7)

    assert targets.director_offer_review_url(internship) == "/director/offers/7/review"
    assert targets.director_offer_review_url(7) == "/director/offers/7/review"
