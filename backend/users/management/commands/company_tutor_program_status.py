"""Phase 6 — observability dump for the Company Tutor program.

Usage::

    python manage.py company_tutor_program_status [--company <id>]

Output is a human-friendly summary (one block per metric). Designed for
ad-hoc operations and pilot readiness checks; not a permanent dashboard.
"""

from __future__ import annotations

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db.models import Count, F, Q

from internships.models import InternshipAssignment, InternshipDailyLogEntry, InternshipExpectedDayException
from users.models import CompanyProfile, CompanyTutor, Invite


User = get_user_model()


class Command(BaseCommand):
    help = "Show key metrics for the Company Tutor program."

    def add_arguments(self, parser):
        parser.add_argument(
            "--company",
            type=int,
            default=None,
            help="Restrict metrics to a single CompanyProfile id.",
        )

    def handle(self, *args, **options):
        company_filter = options.get("company")
        companies = CompanyProfile.objects.all()
        if company_filter:
            companies = companies.filter(pk=company_filter)
            if not companies.exists():
                self.stdout.write(self.style.ERROR(f"Empresa {company_filter} não encontrada."))
                return

        total_companies = companies.count()
        opted_in = companies.filter(uses_tutors=True).count()

        self._heading("Empresas")
        self.stdout.write(f"Total: {total_companies}")
        self.stdout.write(f"uses_tutors=True: {opted_in}")

        # Tutors -----------------------------------------------------------
        tutors_qs = CompanyTutor.objects.filter(company__in=companies)
        active_tutors = tutors_qs.filter(is_active=True).count()
        inactive_tutors = tutors_qs.filter(is_active=False).count()
        self._heading("Tutores")
        self.stdout.write(f"Ativos: {active_tutors}")
        self.stdout.write(f"Inativos: {inactive_tutors}")

        # Tutors with active assignments while themselves inactive --------
        active_states = (
            InternshipAssignment.STATUS_PROPOSED,
            InternshipAssignment.STATUS_ACCEPTED,
            InternshipAssignment.STATUS_INTERRUPTION_REQUESTED,
        )
        inactive_with_active = tutors_qs.filter(is_active=False).annotate(
            active_count=Count(
                "user__internship_assignments_as_tutor",
                filter=Q(user__internship_assignments_as_tutor__status__in=active_states),
            )
        ).filter(active_count__gt=0).count()
        self.stdout.write(
            f"Inativos com estágios ativos atribuídos: {inactive_with_active} (rever desativação)"
        )

        # Assignments ------------------------------------------------------
        assignments = InternshipAssignment.objects.filter(internship__company__in=companies)
        delegated = assignments.filter(
            company_tutor__isnull=False,
            internship__company__uses_tutors=True,
        ).count()
        non_delegated = assignments.filter(company_tutor__isnull=True).count()
        delegated_active = assignments.filter(
            company_tutor__isnull=False,
            internship__company__uses_tutors=True,
            status__in=active_states,
        ).count()
        self._heading("Estágios")
        self.stdout.write(f"Total: {assignments.count()}")
        self.stdout.write(f"Delegados a tutor: {delegated}")
        self.stdout.write(f"Sem tutor: {non_delegated}")
        self.stdout.write(f"Delegados + em curso: {delegated_active}")

        # Companies that opted in but have zero tutors --------------------
        no_tutors = companies.filter(uses_tutors=True).annotate(
            tutor_count=Count("tutors", filter=Q(tutors__is_active=True), distinct=True)
        ).filter(tutor_count=0).count()
        self.stdout.write(f"Empresas com uses_tutors=True e sem tutores ativos: {no_tutors}")

        # Daily logs / exceptions pending under tutor ---------------------
        pending_logs = InternshipDailyLogEntry.objects.filter(
            assignment__internship__company__in=companies,
            assignment__internship__company__uses_tutors=True,
            assignment__company_tutor__isnull=False,
            status=InternshipDailyLogEntry.STATUS_SUBMITTED,
        ).count()
        pending_exceptions = InternshipExpectedDayException.objects.filter(
            expected_day__assignment__internship__company__in=companies,
            expected_day__assignment__internship__company__uses_tutors=True,
            expected_day__assignment__company_tutor__isnull=False,
            status=InternshipExpectedDayException.STATUS_PENDING,
        ).count()
        self._heading("Operação delegada — pendências")
        self.stdout.write(f"Sumários pendentes (tutor a operar): {pending_logs}")
        self.stdout.write(f"Justificações pendentes (tutor a operar): {pending_exceptions}")

        # Invites ----------------------------------------------------------
        invites = Invite.objects.filter(
            target_role="company_tutor",
            meta__company_id__in=list(companies.values_list("id", flat=True)),
        )
        invites_by_status = (
            invites.values("status").annotate(count=Count("id")).order_by("status")
        )
        self._heading("Convites de tutor")
        if not invites_by_status:
            self.stdout.write("Sem convites registados.")
        else:
            for row in invites_by_status:
                self.stdout.write(f"{row['status']}: {row['count']}")

    def _heading(self, title: str):
        self.stdout.write("")
        self.stdout.write(self.style.MIGRATE_HEADING(title))
