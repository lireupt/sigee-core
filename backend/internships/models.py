import uuid
from decimal import Decimal, ROUND_HALF_UP
from math import ceil

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.core.exceptions import ValidationError
from django.db.models import Q, Sum
from django.core.validators import FileExtensionValidator, MaxValueValidator, MinValueValidator

ALLOWED_DOCUMENT_EXTENSIONS = ["pdf", "png", "jpg", "jpeg", "webp"]

from users.models import CompanyProfile, Course, SchoolYear
from internships.utils.schedule import WEEKDAY_CHOICES, WEEKDAY_ORDER


class InternshipOffer(models.Model):
    STATUS_DRAFT = "draft"
    STATUS_PENDING = "pending_review"
    STATUS_PUBLISHED = "published"
    STATUS_CLOSED = "closed"
    STATUS_CHOICES = [
        (STATUS_DRAFT, "Draft"),
        (STATUS_PENDING, "Pending Review"),
        (STATUS_PUBLISHED, "Published"),
        (STATUS_CLOSED, "Closed"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(CompanyProfile, on_delete=models.CASCADE, related_name="offers")
    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name="internship_offers")
    school_year = models.ForeignKey(
        SchoolYear,
        on_delete=models.PROTECT,
        related_name="internship_offers",
        null=True,
        blank=True,
    )
    title = models.CharField(max_length=255)
    description = models.TextField()
    location = models.CharField(max_length=255, blank=True)
    vacancies = models.PositiveIntegerField()
    area = models.CharField(max_length=100)
    requirements = models.TextField(blank=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_DRAFT)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="reviewed_offers",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(blank=True)
    course_review_required = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["course", "school_year"], name="internships_course__ed9791_idx"),
            models.Index(fields=["school_year", "status"], name="internships_school__5ab026_idx"),
        ]

    def __str__(self):
        return f"{self.title} ({self.company})"


class InternshipPlacement(models.Model):
    STATUS_PLANNED = "planned"
    STATUS_ACTIVE = "active"
    STATUS_FINISHED = "finished"
    STATUS_CANCELLED = "cancelled"
    STATUS_CHOICES = [
        (STATUS_PLANNED, "Planned"),
        (STATUS_ACTIVE, "Active"),
        (STATUS_FINISHED, "Finished"),
        (STATUS_CANCELLED, "Cancelled"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="placements",
        limit_choices_to={"role": "student"},
    )
    offer = models.ForeignKey(InternshipOffer, on_delete=models.CASCADE, related_name="placements")
    company = models.ForeignKey(
        CompanyProfile,
        on_delete=models.CASCADE,
        related_name="placements",
        null=True,
        blank=True,
    )
    academic_year = models.CharField(max_length=20, blank=True)
    start_date = models.DateField()
    end_date = models.DateField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PLANNED)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="placements_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.student} -> {self.offer}"


class Internship(models.Model):
    SOURCE_COMPANY_CREATED = "company_created"
    SOURCE_COMPANY_TUTOR_CREATED = "company_tutor_created"
    SOURCE_DIRECTOR_CREATED = "director_created"
    SOURCE_SUPER_DIRECTOR_CREATED = "super_director_created"
    SOURCE_CHOICES = [
        (SOURCE_COMPANY_CREATED, "Company created"),
        (SOURCE_COMPANY_TUTOR_CREATED, "Company tutor created"),
        (SOURCE_DIRECTOR_CREATED, "Director created"),
        (SOURCE_SUPER_DIRECTOR_CREATED, "Super director created"),
    ]

    STATUS_DRAFT = "draft"
    STATUS_SUBMITTED = "submitted"
    STATUS_APPROVED = "approved"
    STATUS_REJECTED = "rejected"
    STATUS_ACTIVE = "active"
    STATUS_COMPLETED = "completed"
    STATUS_CANCELLED = "cancelled"
    STATUS_CHOICES = [
        (STATUS_DRAFT, "Draft"),
        (STATUS_SUBMITTED, "Submitted"),
        (STATUS_APPROVED, "Approved"),
        (STATUS_REJECTED, "Rejected"),
        (STATUS_ACTIVE, "Active"),
        (STATUS_COMPLETED, "Completed"),
        (STATUS_CANCELLED, "Cancelled"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(CompanyProfile, on_delete=models.CASCADE, related_name="internships")
    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name="internships")
    school_year = models.ForeignKey(
        SchoolYear,
        on_delete=models.PROTECT,
        related_name="internships",
        null=True,
        blank=True,
    )
    title = models.CharField(max_length=255)
    description = models.TextField()
    location = models.CharField(max_length=255, blank=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    schedule = models.CharField(max_length=255, blank=True)
    suggested_start_date = models.DateField(null=True, blank=True)
    suggested_end_date = models.DateField(null=True, blank=True)
    suggested_weekdays = models.JSONField(default=list, blank=True)
    suggested_time_start = models.TimeField(null=True, blank=True)
    suggested_time_end = models.TimeField(null=True, blank=True)
    suggested_break_minutes = models.PositiveIntegerField(default=0)
    suggested_total_minutes = models.PositiveIntegerField(null=True, blank=True)
    suggested_daily_minutes = models.PositiveIntegerField(null=True, blank=True)
    schedule_notes = models.TextField(blank=True)
    required_total_minutes = models.PositiveIntegerField(null=True, blank=True)
    planned_start_date = models.DateField(null=True, blank=True)
    # Dormant legacy layer kept for backward compatibility only. The active
    # planning flow is company `suggested_*` -> director `final_*`.
    proposed_start_date = models.DateField(null=True, blank=True)
    proposed_end_date = models.DateField(null=True, blank=True)
    proposed_weekdays = models.JSONField(default=list, blank=True)
    proposed_time_start = models.TimeField(null=True, blank=True)
    proposed_time_end = models.TimeField(null=True, blank=True)
    proposed_break_minutes = models.PositiveIntegerField(default=0)
    proposed_total_minutes = models.PositiveIntegerField(null=True, blank=True)

    final_start_date = models.DateField(null=True, blank=True)
    final_end_date = models.DateField(null=True, blank=True)
    final_weekdays = models.JSONField(default=list, blank=True)
    final_time_start = models.TimeField(null=True, blank=True)
    final_time_end = models.TimeField(null=True, blank=True)
    final_break_minutes = models.PositiveIntegerField(default=0)
    final_total_minutes = models.PositiveIntegerField(null=True, blank=True)
    final_planning_locked = models.BooleanField(default=False)
    final_planning_approved_at = models.DateTimeField(null=True, blank=True)
    final_planning_approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="internships_final_planning_approved",
    )
    final_planning_last_changed_at = models.DateTimeField(null=True, blank=True)
    final_planning_last_changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="internships_final_planning_changed",
    )
    finalized_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="internships_finalized",
    )
    finalized_at = models.DateTimeField(null=True, blank=True)
    required_skills = models.TextField(blank=True)
    slots = models.PositiveIntegerField(default=1)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_DRAFT)
    submitted_at = models.DateTimeField(null=True, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    rejected_at = models.DateTimeField(null=True, blank=True)
    activated_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    archived_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="internships_created",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="internships_updated",
    )
    created_on_behalf_of_company = models.BooleanField(default=False)
    created_by_context = models.CharField(max_length=64, blank=True)
    source = models.CharField(max_length=40, choices=SOURCE_CHOICES, default=SOURCE_COMPANY_CREATED)
    rejection_reason = models.TextField(blank=True, null=True)
    course_review_required = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status"]),
            models.Index(fields=["company"]),
            models.Index(fields=["course", "school_year"], name="internships_course__c59f53_idx"),
            models.Index(fields=["school_year", "status"], name="internships_school__317c2c_idx"),
            models.Index(fields=["archived_at"]),
            models.Index(fields=["submitted_at"]),
        ]

    def __str__(self):
        return f"{self.title} ({self.company})"

    def mark_submitted(self, user):
        if self.status != self.STATUS_DRAFT:
            raise ValueError("Only draft internships can be submitted.")
        now = timezone.now()
        self.status = self.STATUS_SUBMITTED
        self.submitted_at = now
        self.updated_by = user

    def mark_approved(self, user):
        if self.status != self.STATUS_SUBMITTED:
            raise ValueError("Only submitted internships can be approved.")
        now = timezone.now()
        self.status = self.STATUS_APPROVED
        self.reviewed_at = now
        self.approved_at = now
        self.rejected_at = None
        self.rejection_reason = ""
        self.updated_by = user

    def mark_rejected(self, user, reason):
        if self.status != self.STATUS_SUBMITTED:
            raise ValueError("Only submitted internships can be rejected.")
        now = timezone.now()
        self.status = self.STATUS_REJECTED
        self.reviewed_at = now
        self.rejected_at = now
        self.approved_at = None
        self.rejection_reason = reason or "Rejected."
        self.updated_by = user

    def mark_active(self, user):
        if self.status != self.STATUS_APPROVED:
            raise ValueError("Only approved internships can be activated.")
        now = timezone.now()
        self.status = self.STATUS_ACTIVE
        self.activated_at = now
        self.updated_by = user

    def mark_completed(self, user):
        if self.status != self.STATUS_ACTIVE:
            raise ValueError("Only active internships can be completed.")
        now = timezone.now()
        self.status = self.STATUS_COMPLETED
        self.completed_at = now
        self.updated_by = user

    def get_planning_readiness(self):
        from internships.services.planning import get_internship_planning_readiness

        return get_internship_planning_readiness(internship=self)

    def occupied_slots(self):
        """Número de vagas ocupadas (atribuições que reservam uma vaga).

        Conta apenas atribuições que ainda consomem uma vaga (proposta pendente
        ou aceite). Atribuições recusadas, canceladas ou interrompidas libertam
        a vaga e não são contabilizadas. Se a queryset tiver anotado
        ``occupied_slots_count`` (ver ``InternshipViewSet``), reutiliza esse
        valor para evitar uma query adicional.
        """
        annotated = getattr(self, "occupied_slots_count", None)
        if annotated is not None:
            return annotated
        return self.assignments.filter(
            status__in=InternshipAssignment.SLOT_OCCUPYING_STATUSES
        ).count()

    def available_slots(self):
        """Vagas ainda disponíveis para novas propostas (nunca negativo)."""
        return max((self.slots or 0) - self.occupied_slots(), 0)

    def clean(self):
        if self.suggested_time_start and self.suggested_time_end:
            if self.suggested_time_start >= self.suggested_time_end:
                raise ValidationError({"suggested_time_end": "End time must be after start time."})
        if self.final_time_start and self.final_time_end:
            if self.final_time_start >= self.final_time_end:
                raise ValidationError({"final_time_end": "End time must be after start time."})
        if self.final_start_date and self.final_end_date and self.final_end_date < self.final_start_date:
            raise ValidationError({"final_end_date": "Fim deve ser igual ou posterior ao início."})
        if (
            self.final_time_start
            and self.final_time_end
            and self.final_total_minutes
        ):
            from internships.services.planning import compute_daily_minutes

            window_minutes = compute_daily_minutes(
                time_start=self.final_time_start,
                time_end=self.final_time_end,
                break_minutes=self.final_break_minutes,
            )
            if window_minutes is not None and int(self.final_total_minutes or 0) != int(window_minutes):
                raise ValidationError(
                    {"final_total_minutes": "O total diário final tem de ser coerente com o horário e a pausa definidos."}
                )


class FinalPlanningRevision(models.Model):
    internship = models.ForeignKey(
        Internship,
        on_delete=models.CASCADE,
        related_name="final_planning_revisions",
    )
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="final_planning_revisions",
    )
    changed_at = models.DateTimeField(default=timezone.now)
    reason = models.TextField()
    previous_values = models.JSONField(default=dict)
    new_values = models.JSONField(default=dict)
    revision_number = models.PositiveIntegerField()

    class Meta:
        ordering = ["-changed_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["internship", "revision_number"],
                name="uniq_final_plan_rev_no",
            )
        ]
        indexes = [
            models.Index(fields=["internship", "-changed_at"], name="fplan_rev_int_chg_idx"),
        ]

    def __str__(self):
        return f"{self.internship_id} revision {self.revision_number}"


class InternshipScheduleDay(models.Model):
    PHASE_SUGGESTED = "suggested"
    PHASE_FINAL = "final"
    PHASE_CHOICES = [
        (PHASE_SUGGESTED, "Suggested"),
        (PHASE_FINAL, "Final"),
    ]

    internship = models.ForeignKey(
        Internship,
        on_delete=models.CASCADE,
        related_name="schedule_days",
    )
    phase = models.CharField(max_length=20, choices=PHASE_CHOICES)
    weekday = models.CharField(max_length=3, choices=WEEKDAY_CHOICES)
    expected_hours = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["internship_id", "phase", "weekday"]
        constraints = [
            models.UniqueConstraint(
                fields=["internship", "phase", "weekday"],
                name="uniq_internship_schedule_day_phase_weekday",
            ),
            models.CheckConstraint(
                condition=Q(is_active=False) | Q(expected_hours__gt=0),
                name="internship_schedule_day_active_hours_gt_zero",
            ),
            models.CheckConstraint(
                condition=Q(weekday__in=WEEKDAY_ORDER),
                name="internship_schedule_day_weekday_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["internship", "phase", "is_active"]),
            models.Index(fields=["phase", "weekday"]),
        ]

    def __str__(self):
        return f"{self.internship_id} {self.phase} {self.weekday}"

    def clean(self):
        if self.weekday not in WEEKDAY_ORDER:
            raise ValidationError({"weekday": "Invalid weekday code."})
        if self.is_active and Decimal(self.expected_hours or 0) <= 0:
            raise ValidationError({"expected_hours": "Expected hours must be greater than zero for active days."})


class CourseYearRequirement(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="year_requirements")
    academic_year = models.CharField(max_length=20)
    required_minutes = models.PositiveIntegerField(default=0)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-academic_year"]
        constraints = [
            models.UniqueConstraint(fields=["course", "academic_year"], name="uniq_course_academic_year"),
        ]

    def __str__(self):
        return f"{self.course} - {self.academic_year}"


class InternshipAssignment(models.Model):
    OPERATIONAL_INSTITUTIONAL_COMPANY = "institutional_company"
    OPERATIONAL_ASSIGNED_TO_TUTOR = "assigned_to_tutor"
    OPERATIONAL_NEEDS_REASSIGNMENT = "needs_reassignment"
    OPERATIONAL_ORPHANED = "orphaned"
    OPERATIONAL_STATE_CHOICES = [
        (OPERATIONAL_INSTITUTIONAL_COMPANY, "Institutional company"),
        (OPERATIONAL_ASSIGNED_TO_TUTOR, "Assigned to tutor"),
        (OPERATIONAL_NEEDS_REASSIGNMENT, "Needs reassignment"),
        (OPERATIONAL_ORPHANED, "Orphaned"),
    ]

    STATUS_PROPOSED = "proposed"
    STATUS_ACCEPTED = "accepted"
    STATUS_INTERRUPTION_REQUESTED = "interruption_requested"
    STATUS_INTERRUPTED = "interrupted"
    STATUS_CLOSED_EARLY = "closed_early"
    STATUS_COMPLETED = "completed"
    STATUS_DECLINED = "declined"
    STATUS_CANCELLED = "cancelled"
    STATUS_CHOICES = [
        (STATUS_PROPOSED, "Proposed"),
        (STATUS_ACCEPTED, "Accepted"),
        (STATUS_INTERRUPTION_REQUESTED, "Interruption requested"),
        (STATUS_INTERRUPTED, "Interrupted"),
        (STATUS_CLOSED_EARLY, "Closed early"),
        (STATUS_COMPLETED, "Completed"),
        (STATUS_DECLINED, "Declined"),
        (STATUS_CANCELLED, "Cancelled"),
    ]
    ACTIVE_STATES = (STATUS_ACCEPTED,)
    # Estados que reservam efetivamente uma vaga da proposta:
    #   - proposed: proposta pendente de resposta do aluno;
    #   - accepted: aluno colocado (estado operacional ativo);
    #   - interruption_requested: aluno ainda colocado enquanto o pedido de
    #     interrupção não é decidido (ainda não saiu da vaga).
    # Estados terminais/de saída — declined, cancelled, interrupted,
    # closed_early, completed — libertam a vaga, que volta a ficar disponível
    # para outro aluno. A disponibilidade é sempre calculada sobre as
    # atribuições atuais que ocupam vaga, nunca sobre o histórico.
    SLOT_OCCUPYING_STATUSES = (
        STATUS_PROPOSED,
        STATUS_ACCEPTED,
        STATUS_INTERRUPTION_REQUESTED,
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    internship = models.ForeignKey(Internship, on_delete=models.CASCADE, related_name="assignments")
    enrollment = models.ForeignKey(
        "users.StudentEnrollment",
        on_delete=models.PROTECT,
        related_name="assignments",
    )
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default=STATUS_PROPOSED)
    proposed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="internship_assignments_proposed",
        limit_choices_to={"role__in": ["director", "super_director"]},
    )
    proposed_at = models.DateTimeField(default=timezone.now)
    responded_at = models.DateTimeField(null=True, blank=True)
    note = models.TextField(blank=True, null=True)
    interruption_requested_at = models.DateTimeField(null=True, blank=True)
    interruption_requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="internship_assignments_interruption_requested",
        limit_choices_to={"role__in": ["company", "company_tutor"]},
    )
    interruption_reason = models.TextField(blank=True, null=True)
    interruption_decided_at = models.DateTimeField(null=True, blank=True)
    interruption_decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="internship_assignments_interruption_decided",
        limit_choices_to={"role__in": ["director", "super_director"]},
    )
    interruption_decision_note = models.TextField(blank=True, null=True)
    closed_early_at = models.DateTimeField(null=True, blank=True)
    closed_early_reason = models.TextField(blank=True, null=True)
    archived_at = models.DateTimeField(null=True, blank=True)
    retention_expires_at = models.DateTimeField(null=True, blank=True)
    company_classification = models.PositiveSmallIntegerField(null=True, blank=True)
    company_evaluation_comment = models.TextField(blank=True, null=True)
    company_completion_confirmed = models.BooleanField(default=False)
    company_evaluated_at = models.DateTimeField(null=True, blank=True)
    company_evaluated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="internship_assignments_company_evaluated",
        limit_choices_to={"role__in": ["company", "company_tutor"]},
    )
    # Phase 1 of the Company Tutor rollout: both nullable, no behavior bound to
    # them yet. ``company_tutor`` is populated only when a director (Phase 3+)
    # assigns a tutor; ``company_location`` records the specific operational
    # unit. While both are NULL, the assignment behaves exactly as before.
    company_tutor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="internship_assignments_as_tutor",
        limit_choices_to={"role": "company_tutor"},
    )
    company_location = models.ForeignKey(
        "users.CompanyLocation",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="internship_assignments",
    )
    assignment_operational_state = models.CharField(
        max_length=32,
        choices=OPERATIONAL_STATE_CHOICES,
        default=OPERATIONAL_INSTITUTIONAL_COMPANY,
    )

    class Meta:
        ordering = ["-proposed_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["enrollment"],
                condition=models.Q(status__in=["accepted"]),
                name="uniq_active_assignment_per_enrollment",
            ),
        ]
        indexes = [
            models.Index(fields=["status", "retention_expires_at"]),
            models.Index(fields=["archived_at"]),
            models.Index(
                fields=["assignment_operational_state", "status"],
                name="internships_assignm_32b8e9_idx",
            ),
        ]

    def __str__(self):
        return f"{self.enrollment} -> {self.internship}"

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.status == self.STATUS_ACCEPTED:
            InternshipDailyLog.ensure_for_assignment(self)
            from internships.services.expected_days import generate_expected_days_for_assignment

            generate_expected_days_for_assignment(self, refresh=True)


class AssignmentOperationalResponsibilityHistory(models.Model):
    ACTOR_COMPANY = "company"
    ACTOR_COMPANY_TUTOR = "company_tutor"
    ACTOR_CHOICES = [
        (ACTOR_COMPANY, "Company"),
        (ACTOR_COMPANY_TUTOR, "Company tutor"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    assignment = models.ForeignKey(
        InternshipAssignment,
        on_delete=models.CASCADE,
        related_name="operational_responsibility_history",
    )
    previous_company_tutor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="previous_operational_responsibility_entries",
        limit_choices_to={"role": "company_tutor"},
    )
    new_company_tutor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="new_operational_responsibility_entries",
        limit_choices_to={"role": "company_tutor"},
    )
    previous_actor_role = models.CharField(max_length=32, choices=ACTOR_CHOICES)
    new_actor_role = models.CharField(max_length=32, choices=ACTOR_CHOICES)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="operational_responsibility_changes",
    )
    reason = models.CharField(max_length=255, blank=True)
    note = models.TextField(blank=True)
    effective_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-effective_at", "-created_at"]
        indexes = [
            models.Index(fields=["assignment", "-effective_at"]),
            models.Index(fields=["previous_company_tutor"]),
            models.Index(fields=["new_company_tutor"]),
        ]

    def __str__(self):
        return f"{self.assignment_id}: {self.previous_actor_role} -> {self.new_actor_role}"


class InternshipFollowUpRecord(models.Model):
    CONTACT_IN_PERSON = "in_person"
    CONTACT_PHONE = "phone"
    CONTACT_ONLINE_MEETING = "online_meeting"
    CONTACT_EMAIL = "email"
    CONTACT_OTHER = "other"
    CONTACT_TYPE_CHOICES = [
        (CONTACT_IN_PERSON, "In person"),
        (CONTACT_PHONE, "Phone"),
        (CONTACT_ONLINE_MEETING, "Online meeting"),
        (CONTACT_EMAIL, "Email"),
        (CONTACT_OTHER, "Other"),
    ]

    PARTICIPANTS_STUDENT = "student"
    PARTICIPANTS_TUTOR = "tutor"
    PARTICIPANTS_COMPANY = "company"
    PARTICIPANTS_STUDENT_AND_TUTOR = "student_and_tutor"
    PARTICIPANTS_STUDENT_AND_COMPANY = "student_and_company"
    PARTICIPANTS_TUTOR_AND_COMPANY = "tutor_and_company"
    PARTICIPANTS_ALL = "all"
    PARTICIPANTS_OTHER = "other"
    PARTICIPANTS_CHOICES = [
        (PARTICIPANTS_STUDENT, "Student"),
        (PARTICIPANTS_TUTOR, "Tutor"),
        (PARTICIPANTS_COMPANY, "Company"),
        (PARTICIPANTS_STUDENT_AND_TUTOR, "Student and tutor"),
        (PARTICIPANTS_STUDENT_AND_COMPANY, "Student and company"),
        (PARTICIPANTS_TUTOR_AND_COMPANY, "Tutor and company"),
        (PARTICIPANTS_ALL, "All"),
        (PARTICIPANTS_OTHER, "Other"),
    ]

    VISIBILITY_INTERNAL_SCHOOL = "internal_school"
    VISIBILITY_SHARED_STUDENT = "shared_student"
    VISIBILITY_SHARED_COMPANY = "shared_company"
    VISIBILITY_SHARED_ALL = "shared_all"
    VISIBILITY_CHOICES = [
        (VISIBILITY_INTERNAL_SCHOOL, "Internal school"),
        (VISIBILITY_SHARED_STUDENT, "Shared with student"),
        (VISIBILITY_SHARED_COMPANY, "Shared with company/tutor"),
        (VISIBILITY_SHARED_ALL, "Shared with all"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    assignment = models.ForeignKey(
        InternshipAssignment,
        on_delete=models.CASCADE,
        related_name="follow_up_records",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="internship_follow_up_records_created",
    )
    contact_date = models.DateTimeField()
    contact_type = models.CharField(max_length=32, choices=CONTACT_TYPE_CHOICES)
    participants = models.CharField(max_length=32, choices=PARTICIPANTS_CHOICES)
    participant_notes = models.TextField(blank=True)
    summary = models.TextField()
    internal_notes = models.TextField(blank=True)
    next_steps = models.TextField(blank=True)
    requires_follow_up = models.BooleanField(default=False)
    follow_up_due_date = models.DateField(null=True, blank=True)
    visibility = models.CharField(
        max_length=32,
        choices=VISIBILITY_CHOICES,
        default=VISIBILITY_INTERNAL_SCHOOL,
    )
    archived_at = models.DateTimeField(null=True, blank=True)
    archived_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="internship_follow_up_records_archived",
    )
    archive_reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-contact_date", "-created_at", "-id"]
        indexes = [
            models.Index(fields=["assignment", "contact_date"], name="internships_assignm_6efeed_idx"),
            models.Index(fields=["assignment", "visibility"], name="internships_assignm_a77c10_idx"),
            models.Index(fields=["assignment", "archived_at"], name="internships_fup_arch_idx"),
            models.Index(fields=["requires_follow_up", "follow_up_due_date"], name="internships_require_87d36e_idx"),
        ]

    def __str__(self):
        return f"{self.assignment_id}: {self.contact_date:%Y-%m-%d} {self.contact_type}"


class InternshipContinuationDecision(models.Model):
    STATUS_PENDING = "pending"
    STATUS_APPROVED = "approved"
    STATUS_REJECTED = "rejected"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_APPROVED, "Approved"),
        (STATUS_REJECTED, "Rejected"),
    ]

    previous_enrollment = models.ForeignKey(
        "users.StudentEnrollment",
        on_delete=models.PROTECT,
        related_name="continuation_decisions_from",
    )
    next_enrollment = models.ForeignKey(
        "users.StudentEnrollment",
        on_delete=models.PROTECT,
        related_name="continuation_decisions_to",
    )
    previous_assignment = models.ForeignKey(
        "internships.InternshipAssignment",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="continuation_decisions",
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    decision_note = models.TextField(blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="internship_continuation_decisions_made",
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="internship_continuation_decisions_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["previous_enrollment", "next_enrollment"],
                name="uniq_internship_continuation_enrollment_pair",
            ),
        ]
        indexes = [
            models.Index(fields=["status", "created_at"], name="intern_cont_status_created_idx"),
        ]

    def __str__(self):
        return f"{self.previous_enrollment_id} -> {self.next_enrollment_id} ({self.status})"


class FinalEvaluationPolicy(models.Model):
    WEIGHT_DECIMAL_PLACES = Decimal("0.0001")

    school_year = models.ForeignKey(
        SchoolYear,
        on_delete=models.PROTECT,
        related_name="final_evaluation_policies",
    )
    course = models.ForeignKey(
        Course,
        on_delete=models.PROTECT,
        related_name="final_evaluation_policies",
    )
    attitudes_weight = models.DecimalField(
        max_digits=5,
        decimal_places=4,
        validators=[MinValueValidator(Decimal("0.0001"))],
    )
    knowledge_capabilities_weight = models.DecimalField(
        max_digits=5,
        decimal_places=4,
        validators=[MinValueValidator(Decimal("0.0001"))],
    )
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_final_evaluation_policies",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="updated_final_evaluation_policies",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_active", "course__name", "-school_year__starts_on", "-updated_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["course", "school_year"],
                condition=Q(is_active=True),
                name="uniq_active_final_evaluation_policy_per_course_year",
            ),
        ]
        indexes = [
            models.Index(fields=["school_year", "course", "is_active"]),
        ]

    def __str__(self):
        return f"Final evaluation policy for {self.course} [{self.school_year}]"

    @classmethod
    def _quantize_weight(cls, value: Decimal) -> Decimal:
        return value.quantize(cls.WEIGHT_DECIMAL_PLACES, rounding=ROUND_HALF_UP)

    def clean(self):
        super().clean()
        if self.attitudes_weight is None or self.knowledge_capabilities_weight is None:
            return

        total = self._quantize_weight(Decimal(self.attitudes_weight) + Decimal(self.knowledge_capabilities_weight))
        if total != Decimal("1.0000"):
            raise ValidationError(
                {
                    "knowledge_capabilities_weight": (
                        "A soma dos pesos tem de ser exatamente 1.0000."
                    )
                }
            )

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class DocumentTemplate(models.Model):
    code = models.SlugField()
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    file = models.FileField(
        upload_to="document_templates/",
        validators=[FileExtensionValidator(ALLOWED_DOCUMENT_EXTENSIONS)],
    )
    course = models.ForeignKey(
        Course,
        on_delete=models.PROTECT,
        related_name="document_templates",
        null=True,
        blank=True,
    )
    school_year = models.ForeignKey(
        SchoolYear,
        on_delete=models.PROTECT,
        related_name="document_templates",
        null=True,
        blank=True,
    )
    is_active = models.BooleanField(default=True)
    is_required = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="created_document_templates",
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["code", "name", "-updated_at"]
        indexes = [
            models.Index(fields=["code", "is_active"]),
            models.Index(fields=["course", "school_year", "is_active"]),
        ]

    def __str__(self):
        return f"{self.code}: {self.name}"


class AssignmentDocument(models.Model):
    class Status(models.TextChoices):
        UPLOADED = "uploaded", "Uploaded"
        VALIDATED = "validated", "Validated"
        REJECTED = "rejected", "Rejected"

    assignment = models.ForeignKey(
        InternshipAssignment,
        on_delete=models.CASCADE,
        related_name="documents",
    )
    template = models.ForeignKey(
        DocumentTemplate,
        on_delete=models.SET_NULL,
        related_name="assignment_documents",
        null=True,
        blank=True,
    )
    name = models.CharField(max_length=255)
    file = models.FileField(
        upload_to="assignment_documents/",
        validators=[FileExtensionValidator(ALLOWED_DOCUMENT_EXTENSIONS)],
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.UPLOADED,
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="+",
        null=True,
        blank=True,
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="+",
        null=True,
        blank=True,
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_comment = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-uploaded_at", "-id"]
        indexes = [
            models.Index(fields=["assignment", "status"]),
            models.Index(fields=["assignment", "template"]),
        ]

    def __str__(self):
        return f"{self.assignment_id}:{self.name}"

    def clean(self):
        super().clean()
        errors = {}

        assignment_course = getattr(getattr(self.assignment, "enrollment", None), "course", None) if self.assignment_id else None
        assignment_school_year = (
            getattr(getattr(self.assignment, "enrollment", None), "school_year", None) if self.assignment_id else None
        )

        if self.template_id:
            if self.template.course_id and assignment_course and self.template.course_id != assignment_course.id:
                errors["template"] = "The selected template is not compatible with the assignment course."
            if (
                self.template.school_year_id
                and assignment_school_year
                and self.template.school_year_id != assignment_school_year.id
            ):
                errors["template"] = "The selected template is not compatible with the assignment school year."

        if self.status in {self.Status.VALIDATED, self.Status.REJECTED}:
            if self.reviewed_by is None:
                errors["reviewed_by"] = "This field is required when the document is reviewed."
            if self.reviewed_at is None:
                errors["reviewed_at"] = "This field is required when the document is reviewed."

        if self.status == self.Status.REJECTED and not (self.review_comment or "").strip():
            errors["review_comment"] = "This field is required when the document is rejected."

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class GeneratedAssignmentDocument(models.Model):
    class DocumentType(models.TextChoices):
        FINAL_DAILY_LOG_MAP = "final_daily_log_map", "Final daily log map"

    SOURCE_STATUS_CHOICES = [
        (InternshipAssignment.STATUS_COMPLETED, "Completed"),
        (InternshipAssignment.STATUS_CLOSED_EARLY, "Closed early"),
    ]

    assignment = models.ForeignKey(
        InternshipAssignment,
        on_delete=models.CASCADE,
        related_name="generated_documents",
    )
    document_type = models.CharField(
        max_length=64,
        choices=DocumentType.choices,
    )
    file = models.FileField(
        upload_to="generated_assignment_documents/",
        validators=[FileExtensionValidator(ALLOWED_DOCUMENT_EXTENSIONS)],
    )
    generated_at = models.DateTimeField(auto_now_add=True)
    generated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="+",
        null=True,
        blank=True,
    )
    source_status = models.CharField(
        max_length=32,
        choices=SOURCE_STATUS_CHOICES,
    )
    is_current = models.BooleanField(default=True)

    class Meta:
        ordering = ["-generated_at", "-id"]
        indexes = [
            models.Index(fields=["assignment", "document_type", "is_current"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["assignment", "document_type"],
                condition=Q(is_current=True),
                name="uniq_current_generated_assignment_doc_per_type",
            ),
        ]

    def __str__(self):
        return f"{self.assignment_id}:{self.document_type}"


class InternshipFinalEvaluation(models.Model):
    STATUS_DRAFT = "draft"
    STATUS_SUBMITTED_BY_COMPANY = "submitted_by_company"
    STATUS_REVIEWED_BY_DIRECTOR = "reviewed_by_director"
    STATUS_FINALIZED = "finalized"
    STATUS_CHOICES = [
        (STATUS_DRAFT, "Draft"),
        (STATUS_SUBMITTED_BY_COMPANY, "Submitted by company"),
        (STATUS_REVIEWED_BY_DIRECTOR, "Reviewed by director"),
        (STATUS_FINALIZED, "Finalized"),
    ]

    SCORE_VALIDATORS = [MinValueValidator(0), MaxValueValidator(20)]
    DECIMAL_PLACES = Decimal("0.01")
    ROUNDING_MODE = ROUND_HALF_UP
    DEFAULT_ATTITUDES_WEIGHT = Decimal("0.4000")
    DEFAULT_KNOWLEDGE_CAPABILITIES_WEIGHT = Decimal("0.6000")
    WEIGHT_DECIMAL_PLACES = Decimal("0.0001")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    assignment = models.OneToOneField(
        InternshipAssignment,
        on_delete=models.CASCADE,
        related_name="final_evaluation",
    )
    policy = models.ForeignKey(
        FinalEvaluationPolicy,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="evaluations",
    )
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default=STATUS_DRAFT)
    tutor_name = models.CharField(max_length=255)
    tutor_phone = models.CharField(max_length=50, blank=True)
    orientador_name = models.CharField(max_length=255, blank=True)

    attendance_punctuality = models.PositiveSmallIntegerField(validators=SCORE_VALIDATORS)
    interpersonal_relationship = models.PositiveSmallIntegerField(validators=SCORE_VALIDATORS)
    integration_company_culture = models.PositiveSmallIntegerField(validators=SCORE_VALIDATORS)
    initiative = models.PositiveSmallIntegerField(validators=SCORE_VALIDATORS)

    technical_domain = models.PositiveSmallIntegerField(validators=SCORE_VALIDATORS)
    rigor_quality = models.PositiveSmallIntegerField(validators=SCORE_VALIDATORS)
    safety_rules = models.PositiveSmallIntegerField(validators=SCORE_VALIDATORS)
    technical_competences = models.PositiveSmallIntegerField(validators=SCORE_VALIDATORS)
    report = models.PositiveSmallIntegerField(validators=SCORE_VALIDATORS)

    observations = models.TextField(blank=True)

    company_submitted_at = models.DateTimeField(null=True, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="internship_final_evaluations_reviewed",
        limit_choices_to={"role__in": ["director", "super_director"]},
    )
    finalized_at = models.DateTimeField(null=True, blank=True)
    attitudes_weight_used = models.DecimalField(
        max_digits=5,
        decimal_places=4,
        default=DEFAULT_ATTITUDES_WEIGHT,
        validators=[MinValueValidator(Decimal("0.0001"))],
    )
    knowledge_capabilities_weight_used = models.DecimalField(
        max_digits=5,
        decimal_places=4,
        default=DEFAULT_KNOWLEDGE_CAPABILITIES_WEIGHT,
        validators=[MinValueValidator(Decimal("0.0001"))],
    )

    attitudes_average = models.DecimalField(max_digits=4, decimal_places=2, default=Decimal("0.00"))
    knowledge_capabilities_average = models.DecimalField(max_digits=4, decimal_places=2, default=Decimal("0.00"))
    final_grade = models.DecimalField(max_digits=4, decimal_places=2, default=Decimal("0.00"))

    class Meta:
        ordering = ["-finalized_at", "-company_submitted_at", "-id"]

    def __str__(self):
        return f"Final evaluation for {self.assignment}"

    @classmethod
    def _quantize_grade(cls, value: Decimal) -> Decimal:
        # Keep all persisted derived values at two decimal places using
        # ROUND_HALF_UP so averages and the final grade are deterministic.
        return value.quantize(cls.DECIMAL_PLACES, rounding=cls.ROUNDING_MODE)

    @classmethod
    def _quantize_weight(cls, value: Decimal) -> Decimal:
        return value.quantize(cls.WEIGHT_DECIMAL_PLACES, rounding=cls.ROUNDING_MODE)

    def calculate_attitudes_average(self):
        total = (
            self.attendance_punctuality
            + self.interpersonal_relationship
            + self.integration_company_culture
            + self.initiative
        )
        return self._quantize_grade(Decimal(total) / Decimal("4"))

    def calculate_knowledge_capabilities_average(self):
        total = (
            self.technical_domain
            + self.rigor_quality
            + self.safety_rules
            + self.technical_competences
            + self.report
        )
        return self._quantize_grade(Decimal(total) / Decimal("5"))

    def calculate_final_grade(self, *, attitudes_average=None, knowledge_capabilities_average=None):
        attitudes_average = attitudes_average if attitudes_average is not None else self.calculate_attitudes_average()
        knowledge_capabilities_average = (
            knowledge_capabilities_average
            if knowledge_capabilities_average is not None
            else self.calculate_knowledge_capabilities_average()
        )
        attitudes_weight = self._quantize_weight(
            Decimal(self.attitudes_weight_used or self.DEFAULT_ATTITUDES_WEIGHT)
        )
        knowledge_capabilities_weight = self._quantize_weight(
            Decimal(self.knowledge_capabilities_weight_used or self.DEFAULT_KNOWLEDGE_CAPABILITIES_WEIGHT)
        )
        return self._quantize_grade(
            (attitudes_average * attitudes_weight)
            + (knowledge_capabilities_average * knowledge_capabilities_weight)
        )

    def clean(self):
        super().clean()
        if (
            self.assignment_id
            and self.assignment.status != InternshipAssignment.STATUS_COMPLETED
        ):
            raise ValidationError(
                {"assignment": "A avaliação final só pode existir para atribuições concluídas."}
            )

        total_weight = self._quantize_weight(
            Decimal(self.attitudes_weight_used or self.DEFAULT_ATTITUDES_WEIGHT)
            + Decimal(self.knowledge_capabilities_weight_used or self.DEFAULT_KNOWLEDGE_CAPABILITIES_WEIGHT)
        )
        if total_weight != Decimal("1.0000"):
            raise ValidationError(
                {
                    "knowledge_capabilities_weight_used": (
                        "A soma dos pesos usados tem de ser exatamente 1.0000."
                    )
                }
            )

    def _apply_policy_snapshot_on_create(self):
        if not self.assignment_id or not self._state.adding:
            return

        from internships.services.final_evaluation_policies import resolve_policy_snapshot_for_assignment

        policy, attitudes_weight, knowledge_capabilities_weight = resolve_policy_snapshot_for_assignment(self.assignment)
        if policy is not None:
            self.policy = policy
        self.attitudes_weight_used = attitudes_weight
        self.knowledge_capabilities_weight_used = knowledge_capabilities_weight

    def save(self, *args, **kwargs):
        self._apply_policy_snapshot_on_create()
        attitudes_average = self.calculate_attitudes_average()
        knowledge_capabilities_average = self.calculate_knowledge_capabilities_average()
        self.attitudes_average = attitudes_average
        self.knowledge_capabilities_average = knowledge_capabilities_average
        self.final_grade = self.calculate_final_grade(
            attitudes_average=attitudes_average,
            knowledge_capabilities_average=knowledge_capabilities_average,
        )
        self.full_clean()
        super().save(*args, **kwargs)


class CandidateApplication(models.Model):
    STATUS_APPLIED = "applied"
    STATUS_SHORTLISTED = "shortlisted"
    STATUS_REJECTED = "rejected"
    STATUS_WITHDRAWN = "withdrawn"
    STATUS_CHOICES = [
        (STATUS_APPLIED, "Applied"),
        (STATUS_SHORTLISTED, "Shortlisted"),
        (STATUS_REJECTED, "Rejected"),
        (STATUS_WITHDRAWN, "Withdrawn"),
    ]

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="candidate_applications",
        limit_choices_to={"role": "student"},
    )
    internship_offer = models.ForeignKey(
        Internship,
        on_delete=models.CASCADE,
        related_name="candidate_applications",
    )
    school_year = models.ForeignKey(
        "users.SchoolYear",
        on_delete=models.PROTECT,
        related_name="candidate_applications",
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_APPLIED)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["student", "internship_offer", "school_year"],
                name="uniq_candidate_application_per_offer_year",
            ),
        ]

    def __str__(self):
        return f"{self.student} -> {self.internship_offer} ({self.school_year})"


class TimesheetEntry(models.Model):
    """Legacy hours subsystem.

    Canonical internship tracking now runs through ``InternshipDailyLog`` and
    ``InternshipDailyLogEntry``. ``TimesheetEntry`` is retained only for
    historical compatibility, manual override flows, and legacy reporting.
    """

    SOURCE_STUDENT = "student"
    SOURCE_SUPER_OVERRIDE = "super_director_override"
    SOURCE_CHOICES = [
        (SOURCE_STUDENT, "Student"),
        (SOURCE_SUPER_OVERRIDE, "Super Director Override"),
    ]
    STATUS_DRAFT = "draft"
    STATUS_SUBMITTED = "submitted"
    STATUS_APPROVED = "approved"
    STATUS_REJECTED = "rejected"
    STATUS_CHOICES = [
        (STATUS_DRAFT, "Draft"),
        (STATUS_SUBMITTED, "Submitted"),
        (STATUS_APPROVED, "Approved"),
        (STATUS_REJECTED, "Rejected"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    internship = models.ForeignKey(Internship, on_delete=models.CASCADE, related_name="timesheets")
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="timesheet_entries",
        limit_choices_to={"role": "student"},
    )
    academic_year = models.CharField(max_length=20, blank=True)
    date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    break_minutes = models.PositiveIntegerField(default=0)
    total_minutes = models.PositiveIntegerField(default=0)
    notes = models.TextField(blank=True, null=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_DRAFT)
    submitted_at = models.DateTimeField(null=True, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="timesheets_approved",
    )
    rejection_reason = models.TextField(blank=True, null=True)
    source = models.CharField(max_length=40, choices=SOURCE_CHOICES, default=SOURCE_STUDENT)
    override_note = models.CharField(max_length=255, blank=True, null=True)
    override_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="timesheets_created",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="timesheets_updated",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date"]
        constraints = [
            models.UniqueConstraint(fields=["internship", "student", "date"], name="uniq_timesheet_day"),
        ]

    def __str__(self):
        return f"{self.student} {self.date} ({self.internship})"


class InternshipDailyLog(models.Model):
    STATUS_ACTIVE = "active"
    STATUS_COMPLETED = "completed"
    STATUS_CLOSED = "closed"
    STATUS_CHOICES = [
        (STATUS_ACTIVE, "Active"),
        (STATUS_COMPLETED, "Completed"),
        (STATUS_CLOSED, "Closed"),
    ]

    assignment = models.OneToOneField(
        InternshipAssignment,
        on_delete=models.CASCADE,
        related_name="daily_log",
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="internship_daily_logs",
        limit_choices_to={"role": "student"},
    )
    director = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="internship_daily_logs_supervised",
        null=True,
        blank=True,
        limit_choices_to={"role__in": ["director", "super_director"]},
    )
    company = models.ForeignKey(
        CompanyProfile,
        on_delete=models.PROTECT,
        related_name="internship_daily_logs",
    )
    school_year = models.ForeignKey(
        SchoolYear,
        on_delete=models.PROTECT,
        related_name="internship_daily_logs",
    )
    total_required_hours = models.PositiveIntegerField(default=0)
    approved_hours = models.PositiveIntegerField(default=0)
    submitted_hours = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_ACTIVE)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status"]),
            models.Index(fields=["student", "school_year"]),
            models.Index(fields=["company", "school_year"]),
        ]

    def __str__(self):
        return f"Daily log {self.assignment_id}"

    @staticmethod
    def _required_hours_for_assignment(assignment):
        required_minutes = int(assignment.internship.required_total_minutes or 0) or int(
            assignment.enrollment.required_total_minutes or 0
        )
        if required_minutes <= 0:
            return 0
        return int(ceil(required_minutes / 60))

    def sync_from_assignment(self):
        assignment = self.assignment
        self.student = assignment.enrollment.student_profile.user
        proposed_by = assignment.proposed_by
        self.director = (
            proposed_by
            if getattr(proposed_by, "role", None) in {"director", "super_director"}
            else None
        )
        self.company = assignment.internship.company
        self.school_year = assignment.enrollment.school_year
        if not self.total_required_hours:
            self.total_required_hours = self._required_hours_for_assignment(assignment)

    def clean(self):
        if self.assignment_id and self.assignment.status != InternshipAssignment.STATUS_ACCEPTED:
            raise ValidationError({"assignment": "O diário de estágio só pode existir para atribuições aceites."})

    def save(self, *args, **kwargs):
        self.sync_from_assignment()
        self.full_clean()
        super().save(*args, **kwargs)

    @classmethod
    def ensure_for_assignment(cls, assignment):
        proposed_by = assignment.proposed_by
        defaults = {
            "student": assignment.enrollment.student_profile.user,
            "director": proposed_by if getattr(proposed_by, "role", None) in {"director", "super_director"} else None,
            "company": assignment.internship.company,
            "school_year": assignment.enrollment.school_year,
            "total_required_hours": cls._required_hours_for_assignment(assignment),
        }
        daily_log, created = cls.objects.get_or_create(assignment=assignment, defaults=defaults)
        if not created:
            dirty_fields = []
            for field, value in defaults.items():
                if getattr(daily_log, field) != value:
                    setattr(daily_log, field, value)
                    dirty_fields.append(field)
            if dirty_fields:
                daily_log.full_clean()
                daily_log.save(update_fields=dirty_fields + ["updated_at"])
        return daily_log

    def recalculate_hours(self, *, save=True):
        aggregates = self.entries.aggregate(
            submitted_total=Sum("hours", filter=Q(status__in=[
                InternshipDailyLogEntry.STATUS_SUBMITTED,
                InternshipDailyLogEntry.STATUS_APPROVED,
                InternshipDailyLogEntry.STATUS_NEEDS_CHANGES,
            ])),
            approved_total=Sum("hours", filter=Q(status=InternshipDailyLogEntry.STATUS_APPROVED)),
        )
        submitted_total = int(aggregates.get("submitted_total") or 0)
        approved_total = int(aggregates.get("approved_total") or 0)

        self.submitted_hours = submitted_total
        self.approved_hours = approved_total
        if self.status != self.STATUS_CLOSED:
            self.status = (
                self.STATUS_COMPLETED
                if self.total_required_hours > 0 and approved_total >= self.total_required_hours
                else self.STATUS_ACTIVE
            )

        if save:
            super().save(update_fields=["submitted_hours", "approved_hours", "status", "updated_at"])
        return {
            "submitted_hours": self.submitted_hours,
            "approved_hours": self.approved_hours,
            "remaining_hours": self.get_remaining_hours(),
        }

    def get_total_hours_submitted(self):
        return self.submitted_hours

    def get_total_hours_approved(self):
        return self.approved_hours

    def get_remaining_hours(self):
        return max(0, int(self.total_required_hours or 0) - int(self.approved_hours or 0))


class InternshipDailyLogEntry(models.Model):
    SOURCE_PLANNED = "planned"
    SOURCE_COMPENSATION = "compensation"
    SOURCE_EXTRAORDINARY = "extraordinary"
    SOURCE_TYPE_CHOICES = [
        (SOURCE_PLANNED, "Planned"),
        (SOURCE_COMPENSATION, "Compensation"),
        (SOURCE_EXTRAORDINARY, "Extraordinary"),
    ]

    STATUS_DRAFT = "draft"
    STATUS_SUBMITTED = "submitted"
    STATUS_APPROVED = "approved"
    STATUS_NEEDS_CHANGES = "needs_changes"
    STATUS_REOPENED = "reopened"
    STATUS_CHOICES = [
        (STATUS_DRAFT, "Draft"),
        (STATUS_SUBMITTED, "Submitted"),
        (STATUS_APPROVED, "Approved"),
        (STATUS_NEEDS_CHANGES, "Needs Changes"),
        (STATUS_REOPENED, "Reopened"),
    ]
    # Statuses the student may still edit/resubmit from.
    STUDENT_EDITABLE_STATUSES = (STATUS_DRAFT, STATUS_NEEDS_CHANGES, STATUS_REOPENED)

    # Attendance is a separate dimension from the pedagogical ``status``: the
    # operational responsible (company/tutor) confirms whether the student was
    # present, while the Course Director keeps exclusive pedagogical validation.
    ATTENDANCE_PENDING = "pending"
    ATTENDANCE_PRESENT = "present"
    ATTENDANCE_ABSENT = "absent"
    ATTENDANCE_STATUS_CHOICES = [
        (ATTENDANCE_PENDING, "Pending"),
        (ATTENDANCE_PRESENT, "Present"),
        (ATTENDANCE_ABSENT, "Absent"),
    ]

    daily_log = models.ForeignKey(
        InternshipDailyLog,
        on_delete=models.CASCADE,
        related_name="entries",
    )
    assignment = models.ForeignKey(
        InternshipAssignment,
        on_delete=models.CASCADE,
        related_name="daily_log_entries",
    )
    expected_day = models.ForeignKey(
        "internships.InternshipExpectedLogDay",
        on_delete=models.SET_NULL,
        related_name="daily_log_entries",
        null=True,
        blank=True,
    )
    entry_date = models.DateField()
    hours = models.PositiveIntegerField()
    activities_summary = models.TextField()
    observations_by_student = models.TextField(blank=True)
    source_type = models.CharField(max_length=20, choices=SOURCE_TYPE_CHOICES, default=SOURCE_PLANNED)
    extraordinary_reason = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_DRAFT)
    submitted_at = models.DateTimeField(null=True, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="internship_daily_log_entries_reviewed",
        null=True,
        blank=True,
    )
    director_feedback = models.TextField(blank=True)
    attendance_status = models.CharField(
        max_length=20,
        choices=ATTENDANCE_STATUS_CHOICES,
        default=ATTENDANCE_PENDING,
    )
    attendance_confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="internship_daily_log_entries_attendance_confirmed",
        null=True,
        blank=True,
        limit_choices_to={"role__in": ["company", "company_tutor"]},
    )
    attendance_confirmed_at = models.DateTimeField(null=True, blank=True)
    attendance_note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-entry_date", "-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["assignment", "entry_date"], name="uniq_daily_log_entry_per_assignment_day"),
        ]
        indexes = [
            models.Index(fields=["status", "entry_date"]),
            models.Index(fields=["assignment", "entry_date"]),
            models.Index(fields=["assignment", "source_type"], name="dlogentry_assign_source_idx"),
        ]

    def __str__(self):
        return f"{self.assignment_id} {self.entry_date}"

    def clean(self):
        errors = {}
        today = timezone.localdate()

        if self.daily_log_id and self.assignment_id and self.daily_log.assignment_id != self.assignment_id:
            errors["assignment"] = "A entrada tem de pertencer à mesma atribuição do diário."

        if self.assignment_id and self.assignment.status != InternshipAssignment.STATUS_ACCEPTED:
            errors["assignment"] = "Só é possível criar entradas para atribuições aceites."

        if self.hours is None or self.hours <= 0:
            errors["hours"] = "As horas têm de ser superiores a zero."
        elif self.hours > 24:
            errors["hours"] = "As horas registadas num dia não podem exceder 24."

        if self.entry_date:
            if self.entry_date > today:
                errors["entry_date"] = "A data da entrada não pode estar no futuro."
            internship = getattr(self.assignment, "internship", None) if self.assignment_id else None
            if internship and internship.start_date and self.entry_date < internship.start_date:
                errors["entry_date"] = "A data da entrada está fora do período do estágio."
            if internship and internship.end_date and self.entry_date > internship.end_date:
                errors["entry_date"] = "A data da entrada está fora do período do estágio."

        if self.source_type == self.SOURCE_EXTRAORDINARY:
            if not (self.extraordinary_reason or "").strip():
                errors["extraordinary_reason"] = "O motivo é obrigatório para registos extraordinários."
        elif self.extraordinary_reason:
            self.extraordinary_reason = ""

        if self.expected_day_id:
            if self.expected_day.assignment_id != self.assignment_id:
                errors["expected_day"] = "O dia esperado tem de pertencer à mesma atribuição."
            if self.entry_date and self.expected_day.expected_date != self.entry_date:
                errors["entry_date"] = "A data da entrada tem de coincidir com o dia esperado."
            if self.expected_day.source_type == InternshipExpectedLogDay.SOURCE_COMPENSATION:
                self.source_type = self.SOURCE_COMPENSATION
            elif self.source_type != self.SOURCE_EXTRAORDINARY:
                self.source_type = self.SOURCE_PLANNED
        elif self.source_type == self.SOURCE_COMPENSATION:
            errors["expected_day"] = "Uma compensação tem de estar ligada a um dia esperado de compensação."

        if self.assignment_id and self.entry_date:
            duplicate_exists = (
                InternshipDailyLogEntry.objects.filter(assignment=self.assignment, entry_date=self.entry_date)
                .exclude(pk=self.pk)
                .exists()
            )
            if duplicate_exists:
                errors["entry_date"] = "Já existe um registo para esta data nesta atribuição."

        if self.daily_log_id and self.hours and self.hours > 0:
            occupied_hours = (
                InternshipDailyLogEntry.objects.filter(assignment=self.assignment)
                .exclude(pk=self.pk)
                .aggregate(total=Sum("hours"))
                .get("total")
                or 0
            )
            total_required_hours = int(self.daily_log.total_required_hours or 0)
            if total_required_hours > 0:
                remaining_registerable_hours = max(0, total_required_hours - int(occupied_hours))
                if remaining_registerable_hours <= 0:
                    errors["hours"] = "Esta atribuição já atingiu o total de horas previsto."
                elif int(self.hours) > remaining_registerable_hours:
                    errors["hours"] = (
                        f"As horas registadas neste dia não podem exceder {remaining_registerable_hours} h."
                    )

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        now = timezone.now()
        if self.status in {
            self.STATUS_SUBMITTED,
            self.STATUS_APPROVED,
            self.STATUS_NEEDS_CHANGES,
            self.STATUS_REOPENED,
        } and self.submitted_at is None:
            self.submitted_at = now
        if self.status in {
            self.STATUS_APPROVED,
            self.STATUS_NEEDS_CHANGES,
            self.STATUS_REOPENED,
        } and self.reviewed_at is None:
            self.reviewed_at = now
        super().save(*args, **kwargs)
        self.daily_log.recalculate_hours()
        from internships.services.expected_day_reconciliation import reconcile_expected_days_for_assignment

        reconcile_expected_days_for_assignment(self.assignment)

    def delete(self, *args, **kwargs):
        daily_log = self.daily_log
        assignment = self.assignment
        super().delete(*args, **kwargs)
        daily_log.recalculate_hours()
        from internships.services.expected_day_reconciliation import reconcile_expected_days_for_assignment

        reconcile_expected_days_for_assignment(assignment)


class InternshipDailyLogEvidence(models.Model):
    FILE_TYPE_IMAGE = "image"
    FILE_TYPE_VIDEO = "video"
    FILE_TYPE_DOCUMENT = "document"
    FILE_TYPE_CHOICES = [
        (FILE_TYPE_IMAGE, "Image"),
        (FILE_TYPE_VIDEO, "Video"),
        (FILE_TYPE_DOCUMENT, "Document"),
    ]

    entry = models.ForeignKey(
        InternshipDailyLogEntry,
        on_delete=models.CASCADE,
        related_name="evidence_files",
    )
    file = models.FileField(
        upload_to="internship_daily_logs/evidence/",
        validators=[FileExtensionValidator(ALLOWED_DOCUMENT_EXTENSIONS)],
    )
    file_type = models.CharField(max_length=20, choices=FILE_TYPE_CHOICES)
    caption = models.TextField(blank=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="internship_daily_log_evidence_uploaded",
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["file_type", "created_at"]),
        ]

    def __str__(self):
        return f"Evidence {self.entry_id} ({self.file_type})"


class DailyLogEntryReopenHistory(models.Model):
    """Audited trail of Course Director reopenings of a validated daily log.

    Each row records who reopened a previously validated entry, when, the
    status transition, the mandatory reason and the optional divergence origin.
    Mirrors the structured-history pattern used by ``FinalPlanningRevision``.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    entry = models.ForeignKey(
        InternshipDailyLogEntry,
        on_delete=models.CASCADE,
        related_name="reopen_history",
    )
    reopened_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="daily_log_entry_reopenings",
        null=True,
        blank=True,
    )
    previous_status = models.CharField(max_length=20, choices=InternshipDailyLogEntry.STATUS_CHOICES)
    new_status = models.CharField(max_length=20, choices=InternshipDailyLogEntry.STATUS_CHOICES)
    reason = models.TextField()
    divergence_origin = models.CharField(max_length=40, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["entry", "-created_at"], name="dlog_reopen_entry_created_idx"),
        ]

    def __str__(self):
        return f"Reopen {self.entry_id} {self.previous_status}->{self.new_status}"


class InternshipExpectedLogDay(models.Model):
    SOURCE_PLANNED = "planned"
    SOURCE_COMPENSATION = "compensation"
    SOURCE_EXTRAORDINARY = "extraordinary"
    SOURCE_TYPE_CHOICES = [
        (SOURCE_PLANNED, "Planned"),
        (SOURCE_COMPENSATION, "Compensation"),
        (SOURCE_EXTRAORDINARY, "Extraordinary"),
    ]

    STATUS_PENDING = "pending"
    STATUS_SUBMITTED = "submitted"
    STATUS_APPROVED = "approved"
    STATUS_MISSING = "missing"
    STATUS_EXCUSED = "excused"
    STATUS_NOT_REQUIRED = "not_required"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_SUBMITTED, "Submitted"),
        (STATUS_APPROVED, "Approved"),
        (STATUS_MISSING, "Missing"),
        (STATUS_EXCUSED, "Excused"),
        (STATUS_NOT_REQUIRED, "Not Required"),
    ]

    assignment = models.ForeignKey(
        InternshipAssignment,
        on_delete=models.CASCADE,
        related_name="expected_log_days",
    )
    daily_log = models.ForeignKey(
        InternshipDailyLog,
        on_delete=models.SET_NULL,
        related_name="expected_days",
        null=True,
        blank=True,
    )
    expected_date = models.DateField()
    expected_hours = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    source_weekday = models.CharField(max_length=3, choices=WEEKDAY_CHOICES)
    source_type = models.CharField(max_length=20, choices=SOURCE_TYPE_CHOICES, default=SOURCE_PLANNED)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    entry = models.ForeignKey(
        InternshipDailyLogEntry,
        on_delete=models.SET_NULL,
        related_name="expected_days",
        null=True,
        blank=True,
    )
    # Retroactive planning correction: when a director/super director moves
    # ``final_start_date`` to a date in the past, the expected days generated
    # before "today" are flagged here so they are not immediately treated as
    # missing (no false absences, no reminders) until the regularization window
    # closes. See ``services.expected_day_reconciliation`` and
    # ``services.expected_days``.
    created_by_retroactive_planning = models.BooleanField(default=False)
    retroactive_regularization_until = models.DateField(null=True, blank=True)
    retroactive_planning_reason = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["expected_date", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["assignment", "expected_date"],
                name="uniq_expected_log_day_assignment_date",
            ),
            models.CheckConstraint(
                condition=Q(expected_hours__gt=0),
                name="expected_log_day_hours_gt_zero",
            ),
            models.CheckConstraint(
                condition=Q(source_weekday__in=WEEKDAY_ORDER),
                name="expected_log_day_source_weekday_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["assignment", "expected_date"]),
            models.Index(fields=["status"]),
            models.Index(fields=["assignment", "source_type"], name="expday_assign_source_idx"),
        ]

    def __str__(self):
        return f"{self.assignment_id} {self.expected_date}"

    def clean(self):
        if self.source_weekday not in WEEKDAY_ORDER:
            raise ValidationError({"source_weekday": "Invalid weekday code."})
        if Decimal(self.expected_hours or 0) <= 0:
            raise ValidationError({"expected_hours": "Expected hours must be greater than zero."})


class InternshipExpectedDayException(models.Model):
    TYPE_ABSENCE = "absence"
    TYPE_NON_REQUIRED = "non_required"
    TYPE_CHOICES = [
        (TYPE_ABSENCE, "Absence"),
        (TYPE_NON_REQUIRED, "Non Required"),
    ]

    REASON_MEDICAL = "medical"
    REASON_PERSONAL = "personal"
    REASON_FAMILY = "family"
    REASON_COMPANY = "company"
    REASON_SCHOOL = "school"
    REASON_OTHER = "other"
    REASON_CHOICES = [
        (REASON_MEDICAL, "Medical"),
        (REASON_PERSONAL, "Personal"),
        (REASON_FAMILY, "Family"),
        (REASON_COMPANY, "Company"),
        (REASON_SCHOOL, "School"),
        (REASON_OTHER, "Other"),
    ]

    STATUS_PENDING = "pending"
    STATUS_APPROVED = "approved"
    STATUS_REJECTED = "rejected"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_APPROVED, "Approved"),
        (STATUS_REJECTED, "Rejected"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    expected_day = models.OneToOneField(
        InternshipExpectedLogDay,
        on_delete=models.CASCADE,
        related_name="exception",
    )
    exception_type = models.CharField(max_length=20, choices=TYPE_CHOICES)
    reason_code = models.CharField(max_length=30, choices=REASON_CHOICES)
    student_note = models.TextField(blank=True)
    director_decision_note = models.TextField(blank=True)
    requires_compensation = models.BooleanField(default=False)
    compensation_date = models.DateField(null=True, blank=True)
    compensation_expected_day = models.OneToOneField(
        InternshipExpectedLogDay,
        on_delete=models.SET_NULL,
        related_name="compensation_source_exception",
        null=True,
        blank=True,
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="expected_day_exceptions_submitted",
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="expected_day_exceptions_reviewed",
        null=True,
        blank=True,
    )
    submitted_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-submitted_at", "-id"]
        indexes = [
            models.Index(fields=["status", "exception_type"]),
            models.Index(fields=["submitted_by", "submitted_at"]),
            models.Index(fields=["reviewed_by", "reviewed_at"]),
        ]

    def __str__(self):
        return f"{self.expected_day_id}:{self.exception_type}:{self.status}"


class InternshipExpectedDayExceptionAttachment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    exception = models.ForeignKey(
        InternshipExpectedDayException,
        on_delete=models.CASCADE,
        related_name="attachments",
    )
    file = models.FileField(
        upload_to="internship_expected_day_exceptions/",
        validators=[FileExtensionValidator(ALLOWED_DOCUMENT_EXTENSIONS)],
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="expected_day_exception_attachments_uploaded",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["exception", "created_at"]),
            models.Index(fields=["uploaded_by", "created_at"]),
        ]

    def __str__(self):
        return f"{self.exception_id}:{self.id}"


class InternshipDailyLogReminder(models.Model):
    TYPE_MISSING_SINGLE = "missing_single"
    TYPE_MISSING_MULTIPLE = "missing_multiple"
    TYPE_CHOICES = [
        (TYPE_MISSING_SINGLE, "Missing Single"),
        (TYPE_MISSING_MULTIPLE, "Missing Multiple"),
    ]

    CHANNEL_IN_APP = "in_app"
    CHANNEL_CHOICES = [
        (CHANNEL_IN_APP, "In-App"),
    ]

    STATUS_SENT = "sent"
    STATUS_SUPERSEDED = "superseded"
    STATUS_CHOICES = [
        (STATUS_SENT, "Sent"),
        (STATUS_SUPERSEDED, "Superseded"),
    ]

    assignment = models.ForeignKey(
        InternshipAssignment,
        on_delete=models.CASCADE,
        related_name="daily_log_reminders",
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="internship_daily_log_reminders",
    )
    reminder_type = models.CharField(max_length=20, choices=TYPE_CHOICES)
    missing_dates_snapshot = models.JSONField(default=list)
    missing_count = models.PositiveIntegerField()
    sent_at = models.DateTimeField(default=timezone.now, db_index=True)
    channel = models.CharField(max_length=20, choices=CHANNEL_CHOICES, default=CHANNEL_IN_APP)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_SENT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-sent_at", "-id"]
        indexes = [
            models.Index(fields=["assignment", "sent_at"]),
            models.Index(fields=["student", "sent_at"]),
            models.Index(fields=["reminder_type", "status", "sent_at"]),
        ]

    def __str__(self):
        return f"{self.assignment_id}:{self.reminder_type}:{self.missing_count}"

    def clean(self):
        if self.missing_count <= 0:
            raise ValidationError({"missing_count": "Missing count must be greater than zero."})
        if not isinstance(self.missing_dates_snapshot, list):
            raise ValidationError({"missing_dates_snapshot": "Missing dates snapshot must be a list."})


class InternshipDailySummaryReport(models.Model):
    STATUS_DRAFT = "draft"
    STATUS_SUBMITTED = "submitted"
    STATUS_NEEDS_CHANGES = "needs_changes"
    STATUS_APPROVED = "approved"
    STATUS_CHOICES = [
        (STATUS_DRAFT, "Draft"),
        (STATUS_SUBMITTED, "Submitted"),
        (STATUS_NEEDS_CHANGES, "Needs Changes"),
        (STATUS_APPROVED, "Approved"),
    ]

    assignment = models.OneToOneField(
        InternshipAssignment,
        on_delete=models.CASCADE,
        related_name="daily_summary_report",
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_DRAFT)
    submitted_at = models.DateTimeField(null=True, blank=True)
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="internship_daily_summary_reports_submitted",
        null=True,
        blank=True,
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="internship_daily_summary_reports_reviewed",
        null=True,
        blank=True,
        limit_choices_to={"role__in": ["director", "super_director"]},
    )
    review_feedback = models.TextField(blank=True)
    generated_pdf = models.FileField(
        upload_to="internship_daily_logs/final_reports/",
        null=True,
        blank=True,
        validators=[FileExtensionValidator(ALLOWED_DOCUMENT_EXTENSIONS)],
    )
    generated_pdf_at = models.DateTimeField(null=True, blank=True)
    source_entry_count = models.PositiveIntegerField(default=0)
    source_approved_hours = models.PositiveIntegerField(default=0)
    snapshot_metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "-id"]
        indexes = [
            models.Index(fields=["status"]),
            models.Index(fields=["submitted_at"]),
            models.Index(fields=["reviewed_at"]),
        ]

    def __str__(self):
        return f"{self.assignment_id}:{self.status}"
