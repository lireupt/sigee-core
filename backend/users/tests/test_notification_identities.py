from types import SimpleNamespace

from users.services import notification_identities


def _assignment():
    student_user = SimpleNamespace(id=101)
    company_user = SimpleNamespace(id=202)
    company = SimpleNamespace(id=303, user=company_user)
    internship = SimpleNamespace(company=company)
    school_year = SimpleNamespace(id=404)
    enrollment = SimpleNamespace(
        student_profile=SimpleNamespace(user=student_user),
        school_year=school_year,
    )
    return SimpleNamespace(id="assignment-1", internship=internship, enrollment=enrollment)


def test_daily_log_rejected_identity_uses_entry_fields():
    assignment = _assignment()
    entry = SimpleNamespace(id=11, daily_log_id=12, assignment=assignment)

    identity = notification_identities.daily_log_rejected(entry)

    assert identity.metadata.items() >= {
        "assignment_id": "assignment-1",
        "daily_log_id": "12",
        "entry_id": "11",
    }.items()
    assert identity.dedupe_key_fields == ("assignment_id", "daily_log_id", "entry_id")


def test_exception_rejected_identity_uses_expected_day_and_exception_fields():
    assignment = _assignment()
    expected_day = SimpleNamespace(id=21, assignment=assignment)
    exception = SimpleNamespace(id=22, expected_day_id=21, expected_day=expected_day)

    identity = notification_identities.exception_rejected(exception)

    assert identity.metadata.items() >= {
        "assignment_id": "assignment-1",
        "expected_day_id": "21",
        "exception_id": "22",
    }.items()
    assert identity.dedupe_key_fields == ("assignment_id", "expected_day_id", "exception_id")


def test_assignment_level_identities_share_assignment_dedupe_key():
    assignment = _assignment()
    builders = [
        notification_identities.missing_daily_logs,
        notification_identities.internship_daily_log_missing,
        notification_identities.internship_daily_log_escalation,
        notification_identities.pending_daily_log_review,
        notification_identities.pending_exception,
        notification_identities.required_document_missing,
        notification_identities.ready_to_complete,
    ]

    for builder in builders:
        identity = builder(assignment)
        assert identity.metadata.items() >= {
            "assignment_id": "assignment-1",
            "student_user_id": "101",
            "company_id": "303",
            "company_user_id": "202",
        }.items()
        assert identity.dedupe_key_fields == ("assignment_id",)


def test_final_evaluation_pending_identity_keeps_company_in_dedupe_key():
    identity = notification_identities.final_evaluation_pending(_assignment())

    assert identity.metadata.items() >= {
        "assignment_id": "assignment-1",
        "company_id": "303",
        "company_user_id": "202",
    }.items()
    assert identity.dedupe_key_fields == ("assignment_id", "company_id", "company_user_id")
