"""DEV-only seed for Course Director daily-log UI validation.

Creates a handful of ``InternshipDailyLogEntry`` rows on an existing accepted
assignment, attached to its already-generated ``InternshipExpectedLogDay`` rows,
so the page ``/director/daily-logs/assignments/{id}`` shows entries in every
state the DC needs to validate (submitted / approved / attendance present /
attendance absent), while leaving some expected days without an entry so they
keep surfacing as "Em falta".

Idempotent: entries are keyed by the unique ``(assignment, entry_date)``
constraint, so re-running never duplicates. It only creates what is missing and
prints the resulting state.

This is test/seed data only — it does not change any business rule. Run it in a
development environment:

    docker compose exec web python manage.py seed_director_daily_log_test_data
    # or for another assignment:
    docker compose exec web python manage.py seed_director_daily_log_test_data \
        --assignment <uuid>
"""

from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from internships.models import (
    InternshipAssignment,
    InternshipDailyLog,
    InternshipDailyLogEntry,
    InternshipExpectedLogDay,
)
from internships.services.expected_day_reconciliation import (
    count_missing_expected_days,
    reconcile_expected_days_for_assignment,
)

DEFAULT_ASSIGNMENT_ID = "d3b51d56-74fb-4f72-8cf9-1132109c4775"

# Roles applied to the first usable (past, entry-less) expected days, in order.
# Three plain "submitted", one "approved", one submitted+present, one
# submitted+absent. Any remaining expected days are intentionally left untouched
# so they keep showing as "Em falta".
PLAN = [
    {"role": "submitted", "status": InternshipDailyLogEntry.STATUS_SUBMITTED, "attendance": None},
    {"role": "submitted", "status": InternshipDailyLogEntry.STATUS_SUBMITTED, "attendance": None},
    {"role": "submitted", "status": InternshipDailyLogEntry.STATUS_SUBMITTED, "attendance": None},
    {"role": "approved", "status": InternshipDailyLogEntry.STATUS_APPROVED, "attendance": None},
    {"role": "present", "status": InternshipDailyLogEntry.STATUS_SUBMITTED, "attendance": InternshipDailyLogEntry.ATTENDANCE_PRESENT},
    {"role": "absent", "status": InternshipDailyLogEntry.STATUS_SUBMITTED, "attendance": InternshipDailyLogEntry.ATTENDANCE_ABSENT},
]


class Command(BaseCommand):
    help = "Seed DEV daily-log entries for an assignment so the DC UI can be validated (idempotent)."

    SEED_MARKER = "[SEED]"

    def add_arguments(self, parser):
        parser.add_argument(
            "--assignment",
            dest="assignment_id",
            default=DEFAULT_ASSIGNMENT_ID,
            help="Assignment UUID to seed (default: the one currently under review).",
        )
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Delete this assignment's existing [SEED] entries first, then reseed cleanly.",
        )

    def _resolve_company_actor(self, assignment):
        """A plausible company/tutor user to stamp attendance confirmations."""
        tutor = getattr(assignment, "company_tutor", None)
        if tutor is not None:
            return tutor
        company = getattr(getattr(assignment, "internship", None), "company", None)
        return getattr(company, "user", None)

    def _capped_hours(self, assignment, daily_log, expected_day):
        """Hours that respect the model's remaining-hours validation."""
        planned = int(round(float(expected_day.expected_hours or 0))) or 4
        hours = max(1, min(planned, 24))
        total_required = int(daily_log.total_required_hours or 0)
        if total_required > 0:
            occupied = (
                InternshipDailyLogEntry.objects.filter(assignment=assignment)
                .aggregate(total=Sum("hours"))
                .get("total")
                or 0
            )
            remaining = total_required - int(occupied)
            if remaining <= 0:
                return 0
            hours = max(1, min(hours, remaining))
        return hours

    @transaction.atomic
    def handle(self, *args, **options):
        assignment_id = options["assignment_id"]
        try:
            assignment = (
                InternshipAssignment.objects.select_related(
                    "internship",
                    "internship__company",
                    "internship__company__user",
                    "enrollment__student_profile__user",
                    "company_tutor",
                )
                .get(pk=assignment_id)
            )
        except (InternshipAssignment.DoesNotExist, ValueError, Exception) as exc:  # noqa: BLE001
            raise CommandError(f"Atribuição não encontrada: {assignment_id} ({exc})")

        if assignment.status != InternshipAssignment.STATUS_ACCEPTED:
            raise CommandError(
                f"A atribuição {assignment_id} está em '{assignment.status}'. "
                "Só atribuições 'accepted' têm diário e dias esperados para semear."
            )

        daily_log = InternshipDailyLog.ensure_for_assignment(assignment)
        reconcile_expected_days_for_assignment(assignment)

        student = assignment.enrollment.student_profile.user
        company_actor = self._resolve_company_actor(assignment)
        today = timezone.localdate()
        now = timezone.now()

        reset = options.get("reset", False)
        existing_seed = InternshipDailyLogEntry.objects.filter(
            assignment=assignment, activities_summary__startswith=self.SEED_MARKER
        )

        if reset and existing_seed.exists():
            deleted = 0
            for entry in list(existing_seed):
                entry.delete()  # triggers recalculate_hours + reconcile
                deleted += 1
            self.stdout.write(self.style.WARNING(f"--reset: removidos {deleted} entries [SEED] anteriores."))
            reconcile_expected_days_for_assignment(assignment)
        elif existing_seed.exists():
            # Idempotent no-op: this assignment is already seeded.
            self._print_summary(
                assignment, student, created=0, skipped_existing=existing_seed.count(),
                plan_applied=[], already_seeded=True,
            )
            return

        # Usable expected days: past (so entry_date is not in the future) and
        # without an entry yet, oldest first. Deterministic target window.
        candidates = [
            day
            for day in assignment.expected_log_days.order_by("expected_date", "id")
            if day.expected_date <= today
            and not InternshipDailyLogEntry.objects.filter(
                assignment=assignment, entry_date=day.expected_date
            ).exists()
        ]

        created = 0
        skipped_existing = 0
        plan_applied = []

        for spec, expected_day in zip(PLAN, candidates):
            # Idempotency guard (also covers concurrent/previous runs).
            if InternshipDailyLogEntry.objects.filter(
                assignment=assignment, entry_date=expected_day.expected_date
            ).exists():
                skipped_existing += 1
                continue

            hours = self._capped_hours(assignment, daily_log, expected_day)
            if hours <= 0:
                self.stdout.write(
                    self.style.WARNING(
                        f"  · {expected_day.expected_date}: sem horas disponíveis no total requerido — ignorado."
                    )
                )
                continue

            entry = InternshipDailyLogEntry(
                daily_log=daily_log,
                assignment=assignment,
                expected_day=expected_day,
                entry_date=expected_day.expected_date,
                hours=hours,
                activities_summary=f"[SEED] Registo de teste ({spec['role']}) — {expected_day.expected_date}.",
                observations_by_student="[SEED] Dados de teste para validação da UI do DC.",
                status=spec["status"],
            )
            if spec["status"] == InternshipDailyLogEntry.STATUS_APPROVED:
                entry.reviewed_at = now
            if spec["attendance"] is not None:
                entry.attendance_status = spec["attendance"]
                entry.attendance_confirmed_by = company_actor
                entry.attendance_confirmed_at = now
                if spec["attendance"] == InternshipDailyLogEntry.ATTENDANCE_ABSENT:
                    entry.attendance_note = "[SEED] Empresa reportou que o aluno não compareceu."

            entry.save()  # runs full_clean + reconcile_expected_days_for_assignment
            created += 1
            plan_applied.append((spec["role"], expected_day.expected_date, hours))

        # Final reconciliation pass to guarantee expected-day statuses are fresh.
        reconcile_expected_days_for_assignment(assignment)

        self._print_summary(
            assignment, student, created=created,
            skipped_existing=skipped_existing, plan_applied=plan_applied,
        )

    def _print_summary(self, assignment, student, *, created, skipped_existing, plan_applied, already_seeded=False):
        entries = InternshipDailyLogEntry.objects.filter(assignment=assignment)
        submitted_count = entries.filter(status=InternshipDailyLogEntry.STATUS_SUBMITTED).count()
        approved_count = entries.filter(status=InternshipDailyLogEntry.STATUS_APPROVED).count()
        present_count = entries.filter(attendance_status=InternshipDailyLogEntry.ATTENDANCE_PRESENT).count()
        absent_count = entries.filter(attendance_status=InternshipDailyLogEntry.ATTENDANCE_ABSENT).count()
        missing_count = count_missing_expected_days(assignment)
        expected_total = assignment.expected_log_days.count()

        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS("=== Seed do diário (DC) — resumo ==="))
        self.stdout.write(f"Atribuição:                 {assignment.pk}")
        self.stdout.write(f"Aluno:                      {student.get_full_name() or student.email}")
        self.stdout.write(f"Dias esperados (total):     {expected_total}")
        self.stdout.write("")
        if already_seeded:
            self.stdout.write(
                self.style.WARNING(
                    f"Já semeado: {skipped_existing} entries [SEED] existentes — no-op idempotente. "
                    "Usa --reset para limpar e voltar a semear."
                )
            )
        else:
            self.stdout.write(f"Entries criados nesta execução: {created}")
            self.stdout.write(f"Ignorados (já existiam):        {skipped_existing}")
            if plan_applied:
                self.stdout.write("Plano aplicado:")
                for role, date, hours in plan_applied:
                    self.stdout.write(f"  · {date}  {role:<10} {hours}h")
        self.stdout.write("")
        self.stdout.write("Estado atual da atribuição:")
        self.stdout.write(f"  submitted:                {submitted_count}")
        self.stdout.write(f"  approved:                 {approved_count}")
        self.stdout.write(f"  presença present:         {present_count}")
        self.stdout.write(f"  ausência absent:          {absent_count}")
        self.stdout.write(f"  expected days 'missing':  {missing_count}")
