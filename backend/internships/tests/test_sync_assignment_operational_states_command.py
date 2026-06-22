from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from internships.models import InternshipAssignment
from internships.tests.test_operational_responsibility_service import (
    _assignment,
    _company,
    _course,
    _school_year,
    _tutor,
)
from users.models import SchoolYear


class SyncAssignmentOperationalStatesCommandTests(TestCase):
    def test_command_syncs_existing_operational_states(self):
        year = _school_year()
        course = _course("SYNC01")
        company = _company("sync_states", school_year=year)
        active_without_tutor = _assignment(
            company,
            course,
            year,
            "sync_without",
            status=InternshipAssignment.STATUS_ACCEPTED,
        )
        active_without_tutor.assignment_operational_state = InternshipAssignment.OPERATIONAL_INSTITUTIONAL_COMPANY
        active_without_tutor.save(update_fields=["assignment_operational_state"])

        tutor_user, _ = _tutor(company, "sync_valid")
        with_tutor = _assignment(
            company,
            course,
            year,
            "sync_with",
            status=InternshipAssignment.STATUS_ACCEPTED,
        )
        with_tutor.company_tutor = tutor_user
        with_tutor.assignment_operational_state = InternshipAssignment.OPERATIONAL_INSTITUTIONAL_COMPANY
        with_tutor.save(update_fields=["company_tutor", "assignment_operational_state"])

        no_tutor_model_company = _company("sync_no_tutors", uses_tutors=False, school_year=year)
        institutional = _assignment(
            no_tutor_model_company,
            course,
            year,
            "sync_institutional",
            status=InternshipAssignment.STATUS_ACCEPTED,
        )
        institutional.assignment_operational_state = InternshipAssignment.OPERATIONAL_NEEDS_REASSIGNMENT
        institutional.save(update_fields=["assignment_operational_state"])

        other_company = _company("sync_other", school_year=year)
        foreign_tutor_user, _ = _tutor(other_company, "sync_foreign")
        orphaned = _assignment(
            company,
            course,
            year,
            "sync_orphaned",
            status=InternshipAssignment.STATUS_ACCEPTED,
        )
        orphaned.company_tutor = foreign_tutor_user
        orphaned.assignment_operational_state = InternshipAssignment.OPERATIONAL_ASSIGNED_TO_TUTOR
        orphaned.save(update_fields=["company_tutor", "assignment_operational_state"])

        out = StringIO()
        call_command("sync_assignment_operational_states", stdout=out)

        active_without_tutor.refresh_from_db()
        with_tutor.refresh_from_db()
        institutional.refresh_from_db()
        orphaned.refresh_from_db()
        assert active_without_tutor.assignment_operational_state == InternshipAssignment.OPERATIONAL_NEEDS_REASSIGNMENT
        assert with_tutor.assignment_operational_state == InternshipAssignment.OPERATIONAL_ASSIGNED_TO_TUTOR
        assert institutional.assignment_operational_state == InternshipAssignment.OPERATIONAL_INSTITUTIONAL_COMPANY
        assert orphaned.assignment_operational_state == InternshipAssignment.OPERATIONAL_ORPHANED
        assert "changed=4" in out.getvalue()

    def test_command_dry_run_does_not_write(self):
        year = _school_year()
        course = _course("SYNC02")
        company = _company("sync_dry_run", school_year=year)
        assignment = _assignment(
            company,
            course,
            year,
            "sync_dry_run",
            status=InternshipAssignment.STATUS_ACCEPTED,
        )
        assignment.assignment_operational_state = InternshipAssignment.OPERATIONAL_INSTITUTIONAL_COMPANY
        assignment.save(update_fields=["assignment_operational_state"])

        out = StringIO()
        call_command("sync_assignment_operational_states", "--dry-run", stdout=out)

        assignment.refresh_from_db()
        assert assignment.assignment_operational_state == InternshipAssignment.OPERATIONAL_INSTITUTIONAL_COMPANY
        assert "changed=1" in out.getvalue()
        assert "dry_run=true" in out.getvalue()

    def test_command_can_limit_by_company_and_school_year(self):
        year = _school_year()
        other_year = SchoolYear.objects.create(
            code="2026/2027",
            starts_on="2026-09-01",
            ends_on="2027-08-31",
            status=SchoolYear.STATUS_PLANNED,
        )
        course = _course("SYNC03")
        company = _company("sync_limited", school_year=year)
        other_company = _company("sync_limited_other", school_year=year)
        target = _assignment(company, course, year, "sync_target", status=InternshipAssignment.STATUS_ACCEPTED)
        other_company_assignment = _assignment(
            other_company,
            course,
            year,
            "sync_other_company",
            status=InternshipAssignment.STATUS_ACCEPTED,
        )
        other_year_assignment = _assignment(
            company,
            course,
            other_year,
            "sync_other_year",
            status=InternshipAssignment.STATUS_ACCEPTED,
        )
        for assignment in (target, other_company_assignment, other_year_assignment):
            assignment.assignment_operational_state = InternshipAssignment.OPERATIONAL_INSTITUTIONAL_COMPANY
            assignment.save(update_fields=["assignment_operational_state"])

        call_command(
            "sync_assignment_operational_states",
            "--company-id",
            str(company.id),
            "--school-year-id",
            str(year.id),
            stdout=StringIO(),
        )

        target.refresh_from_db()
        other_company_assignment.refresh_from_db()
        other_year_assignment.refresh_from_db()
        assert target.assignment_operational_state == InternshipAssignment.OPERATIONAL_NEEDS_REASSIGNMENT
        assert (
            other_company_assignment.assignment_operational_state
            == InternshipAssignment.OPERATIONAL_INSTITUTIONAL_COMPANY
        )
        assert (
            other_year_assignment.assignment_operational_state
            == InternshipAssignment.OPERATIONAL_INSTITUTIONAL_COMPANY
        )
