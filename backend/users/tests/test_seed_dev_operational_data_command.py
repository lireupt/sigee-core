from django.core.management import call_command
from django.test import override_settings

from consents.constants import (
    CODE_ADULT_PLATFORM_USAGE_CONSENT,
    CODE_STUDENT_GUARDIAN_AUTHORIZATION,
)
from consents.models import ConsentDocument
from internships.models import CandidateApplication, Internship, InternshipAssignment, TimesheetEntry
from users.models import CompanyProfile, Course, Invite, OperationalGroupMembership, SchoolYear, StudentEnrollment, User
from users.seed_data.dev_operational_data import (
    ACTIVE_SCHOOL_YEAR_CODE,
    DEV_PASSWORD,
    DIRECTOR_INFORMATICA_EMAIL,
    DIRECTOR_TURISMO_EMAIL,
    STUDENT_SPECS,
    SUPER_DIRECTOR_EMAIL,
)


@override_settings(DEBUG=True)
def test_seed_dev_operational_data_command_is_idempotent(db):
    call_command("seed_dev_operational_data")
    call_command("seed_dev_operational_data")

    assert SchoolYear.objects.filter(code=ACTIVE_SCHOOL_YEAR_CODE, status=SchoolYear.STATUS_ACTIVE).count() == 1
    assert Course.objects.filter(code="TUR", name="Turismo", active=True).exists()
    assert Course.objects.filter(code="INF", name="Informática", active=True).exists()

    expected_user_emails = {
        SUPER_DIRECTOR_EMAIL,
        DIRECTOR_TURISMO_EMAIL,
        DIRECTOR_INFORMATICA_EMAIL,
        *(spec["email"] for spec in STUDENT_SPECS),
        "hotel.atlantico@sigee.local",
        "agencia.serra@sigee.local",
        "inovasoft@sigee.local",
        "byterepair@sigee.local",
    }
    assert User.objects.filter(email__in=expected_user_emails).count() == len(expected_user_emails)
    assert User.objects.get(email=SUPER_DIRECTOR_EMAIL).check_password(DEV_PASSWORD)
    assert User.objects.get(email=DIRECTOR_TURISMO_EMAIL).check_password(DEV_PASSWORD)
    assert User.objects.get(email=STUDENT_SPECS[0]["email"]).check_password(DEV_PASSWORD)

    assert StudentEnrollment.objects.filter(school_year__code=ACTIVE_SCHOOL_YEAR_CODE).count() == len(STUDENT_SPECS)
    assert CompanyProfile.objects.filter(legal_name="Agencia Serra").count() == 1
    assert Internship.objects.filter(title="Rececao e Operacao de Front Office").count() == 1
    assert Internship.objects.filter(title="Desenvolvimento Web Full Stack Junior").count() == 1

    assert CandidateApplication.objects.filter(status=CandidateApplication.STATUS_SHORTLISTED).count() >= 4
    assert CandidateApplication.objects.filter(status=CandidateApplication.STATUS_REJECTED).count() >= 2

    assert InternshipAssignment.objects.filter(status=InternshipAssignment.STATUS_PROPOSED).count() == 2
    assert InternshipAssignment.objects.filter(status=InternshipAssignment.STATUS_ACCEPTED).count() == 4

    assert TimesheetEntry.objects.filter(status=TimesheetEntry.STATUS_APPROVED).count() == 8
    assert TimesheetEntry.objects.filter(status=TimesheetEntry.STATUS_SUBMITTED).count() == 3
    assert TimesheetEntry.objects.filter(status=TimesheetEntry.STATUS_REJECTED).count() == 1

    assert Invite.objects.filter(email="pending.turismo.student@sigee.local", status=Invite.STATUS_PENDING).count() == 1
    assert Invite.objects.filter(
        email="mariana.lopes@escola.example",
        status=Invite.STATUS_ACCEPTED,
        target_role="student",
    ).count() == 1

    assert OperationalGroupMembership.objects.filter(user__email=SUPER_DIRECTOR_EMAIL).count() == 4

    # Dev consent documents are created once (idempotent) with the expected flags.
    adult_docs = ConsentDocument.objects.filter(code=CODE_ADULT_PLATFORM_USAGE_CONSENT, version="1.0")
    assert adult_docs.count() == 1
    adult_doc = adult_docs.get()
    assert adult_doc.is_active is True
    assert adult_doc.is_required is True
    assert "platform_admin" in adult_doc.applies_to_roles

    guardian_docs = ConsentDocument.objects.filter(code=CODE_STUDENT_GUARDIAN_AUTHORIZATION, version="1.0")
    assert guardian_docs.count() == 1
    guardian_doc = guardian_docs.get()
    assert guardian_doc.is_active is True
    # Students are never blocked → guardian document must not be required.
    assert guardian_doc.is_required is False
    assert guardian_doc.applies_to_roles == ["student"]


@override_settings(DEBUG=True)
def test_manually_deactivated_consent_document_is_not_reactivated_by_seed(db):
    # A production-like manual edit (deactivating a seeded version) must survive
    # a subsequent seed run — the seed keys on (code, version) and never re-saves.
    call_command("seed_dev_operational_data")
    adult_doc = ConsentDocument.objects.get(code=CODE_ADULT_PLATFORM_USAGE_CONSENT, version="1.0")
    adult_doc.is_active = False
    adult_doc.save(update_fields=["is_active"])

    call_command("seed_dev_operational_data")

    adult_doc.refresh_from_db()
    assert adult_doc.is_active is False
    assert ConsentDocument.objects.filter(code=CODE_ADULT_PLATFORM_USAGE_CONSENT, version="1.0").count() == 1
