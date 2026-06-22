"""Read-only audit for companies created manually before the governance gate.

Lists companies that were created manually (``user_id IS NULL`` and
``managed_by_id IS NOT NULL``) and are already operational (``status =
APPROVED`` and ``activation_status = active``) without onboarding having
been submitted. These records were created under the previous flow,
where the DC could approve+activate in a single transaction. The new
flow requires Super Director approval; this command produces the
inspection report needed to decide which records should be reviewed
manually.

Strictly read-only — no rows are updated, deleted, or migrated. The
Super Director is expected to triage the output and take any corrective
action through the regular UI.
"""

from __future__ import annotations

from django.core.management.base import BaseCommand
from django.db.models import Count, Q

from users.models import (
    CompanyCourseScope,
    CompanyProfile,
    CompanySchoolYearActivation,
)


class Command(BaseCommand):
    help = (
        "Read-only audit listing companies created manually under the legacy "
        "flow that bypassed Super Director approval/activation."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--include-active-assignments",
            action="store_true",
            help=(
                "Annotate each row with whether the company already has "
                "internship assignments. Heuristic — counts CompanyCourseScope "
                "rows and CompanySchoolYearActivation rows. Companies with "
                "either should be kept active even after the governance "
                "tightening."
            ),
        )

    def handle(self, *args, **options):
        qs = (
            CompanyProfile.objects.filter(
                user_id__isnull=True,
                managed_by_id__isnull=False,
                status=CompanyProfile.STATUS_APPROVED,
                activation_status=CompanyProfile.ACTIVATION_ACTIVE,
                onboarding_submitted_at__isnull=True,
            )
            .select_related("managed_by", "approved_by")
            .order_by("created_at")
        )
        rows = list(qs)
        if options.get("include_active_assignments"):
            scope_counts = dict(
                CompanyCourseScope.objects.filter(
                    company_id__in=[c.id for c in rows], is_active=True
                )
                .values_list("company_id")
                .annotate(qty=Count("id"))
                .values_list("company_id", "qty")
            )
            activation_counts = dict(
                CompanySchoolYearActivation.objects.filter(
                    company_id__in=[c.id for c in rows], is_active=True
                )
                .values_list("company_id")
                .annotate(qty=Count("id"))
                .values_list("company_id", "qty")
            )
        else:
            scope_counts = {}
            activation_counts = {}

        self.stdout.write("=== Audit: Companies created under legacy manual flow ===")
        if not rows:
            self.stdout.write("No records match the criteria (none of these "
                              "companies exist).")
            self.stdout.write("summary count=0")
            return

        for company in rows:
            managed_by_email = getattr(company.managed_by, "email", "") or ""
            approved_by_email = getattr(company.approved_by, "email", "") or ""
            line = (
                "company "
                f"id={company.id} "
                f"uuid={company.uuid} "
                f"nif={company.nif} "
                f"legal_name=\"{company.legal_name or company.nome_empresa or company.name}\" "
                f"managed_by={managed_by_email} "
                f"approved_by={approved_by_email} "
                f"approved_at={company.approved_at.isoformat() if company.approved_at else ''}"
            )
            if options.get("include_active_assignments"):
                line += (
                    f" active_scopes={scope_counts.get(company.id, 0)}"
                    f" active_activations={activation_counts.get(company.id, 0)}"
                )
            self.stdout.write(line)

        # Sub-bucket the rows by whether they have operational signal.
        if options.get("include_active_assignments"):
            has_operational = sum(
                1
                for company in rows
                if scope_counts.get(company.id, 0) > 0
                or activation_counts.get(company.id, 0) > 0
            )
            without_operational = len(rows) - has_operational
            self.stdout.write(
                f"summary count={len(rows)} "
                f"with_operational_signal={has_operational} "
                f"without_operational_signal={without_operational}"
            )
        else:
            self.stdout.write(f"summary count={len(rows)}")
