from __future__ import annotations

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from core import audit as domain_audit
from internships.models import FinalPlanningRevision, Internship, InternshipAssignment, InternshipScheduleDay
from internships.services.planning import (
    build_final_planning_signature,
    build_final_planning_snapshot,
    compute_daily_minutes,
)
from internships.services.operational_responsibility import sync_assignment_operational_state
from internships.utils.schedule import replace_internship_schedule_days
from users.models import CompanyLocation, CompanyProfile, CompanyTutor, Course, SchoolYear, StudentEnrollment
from users.services.company_course_scopes import company_course_allowed


def _trim(value):
    return (value or "").strip() if isinstance(value, str) else value


def _company_label(company: CompanyProfile) -> str:
    return (
        getattr(company, "trade_name", "")
        or getattr(company, "legal_name", "")
        or getattr(company, "name", "")
        or getattr(company, "company_email", "")
        or "Empresa"
    )


def _student_profile_for_user(student):
    profile = getattr(student, "student_profile", None)
    if profile is None:
        raise ValidationError({"student_id": "Aluno sem perfil associado."})
    return profile


def _resolve_enrollment(*, student, course: Course, school_year: SchoolYear) -> StudentEnrollment:
    profile = _student_profile_for_user(student)
    enrollment = (
        StudentEnrollment.objects.select_related("course", "school_year", "student_profile__user")
        .filter(
            student_profile=profile,
            school_year=school_year,
            course=course,
            status=StudentEnrollment.STATUS_ENROLLED,
        )
        .order_by("-created_at")
        .first()
    )
    if enrollment is None:
        raise ValidationError({"student_id": "Aluno sem matrícula ativa neste curso e ano letivo."})
    return enrollment


def _validate_company_location(*, company: CompanyProfile, location: CompanyLocation | None):
    if location is None:
        return None
    if location.company_id != company.id:
        raise ValidationError({"company_location": "A unidade não pertence a esta empresa."})
    if not location.is_active:
        raise ValidationError({"company_location": "A unidade está inativa."})
    return location


def _validate_company_tutor(*, company: CompanyProfile, tutor: CompanyTutor | None):
    if tutor is None:
        return None
    if tutor.company_id != company.id:
        raise ValidationError({"company_tutor": "O tutor não pertence a esta empresa."})
    if not tutor.is_active:
        raise ValidationError({"company_tutor": "O tutor está inativo."})
    if getattr(tutor.user, "role", None) != "company_tutor":
        raise ValidationError({"company_tutor": "Tutor com perfil inválido."})
    return tutor


def _source_for_context(acting_context: str) -> str:
    if acting_context == "super_director":
        return Internship.SOURCE_SUPER_DIRECTOR_CREATED
    return Internship.SOURCE_DIRECTOR_CREATED


def _ensure_school_internship_active(*, internship: Internship, actor):
    if internship.status == Internship.STATUS_ACTIVE:
        return
    now = timezone.now()
    internship.status = Internship.STATUS_ACTIVE
    internship.reviewed_at = internship.reviewed_at or now
    internship.approved_at = internship.approved_at or now
    internship.activated_at = internship.activated_at or now
    internship.updated_by = actor
    update_fields = ["status", "reviewed_at", "approved_at", "activated_at", "updated_by", "updated_at"]
    if not internship.finalized_at:
        internship.finalized_at = now
        internship.finalized_by = actor
        update_fields.extend(["finalized_at", "finalized_by"])
    internship.save(update_fields=update_fields)


@transaction.atomic
def update_school_internship_opportunity(
    *,
    actor,
    internship: Internship,
    title: str,
    description: str,
    location: str,
    company_location: CompanyLocation | None = None,
    slots: int = 1,
    final_start_date=None,
    final_end_date=None,
    final_weekdays=None,
    final_days=None,
    final_time_start=None,
    final_time_end=None,
    final_break_minutes: int = 0,
    required_total_minutes: int | None = None,
    explicit_edit: bool = False,
    reason: str = "",
) -> Internship:
    if internship.assignments.filter(status__in=InternshipAssignment.ACTIVE_STATES).exists():
        raise ValidationError({"detail": "Não é possível editar uma oportunidade que já tem aluno atribuído."})

    company = internship.company
    location_obj = _validate_company_location(company=company, location=company_location)
    location_label = _trim(location) or (location_obj.name if location_obj else _company_label(company))
    daily_minutes = compute_daily_minutes(
        time_start=final_time_start,
        time_end=final_time_end,
        break_minutes=final_break_minutes,
    )
    planning_overrides = {
        "planned_start_date": final_start_date,
        "required_total_minutes": required_total_minutes,
        "final_start_date": final_start_date,
        "final_end_date": final_end_date,
        "final_weekdays": final_weekdays or [],
        "final_days": final_days or [],
        "final_time_start": final_time_start,
        "final_time_end": final_time_end,
        "final_break_minutes": int(final_break_minutes or 0),
        "final_total_minutes": daily_minutes,
    }
    current_signature = build_final_planning_signature(internship=internship)
    next_signature = build_final_planning_signature(internship=internship, overrides=planning_overrides)
    planning_changed = current_signature != next_signature
    was_locked = bool(internship.final_planning_locked)
    reason = _trim(reason) or ""
    if was_locked and planning_changed:
        if not explicit_edit:
            raise ValidationError(
                {
                    "detail": "O planeamento final está bloqueado. Confirme a edição explícita para alterar.",
                    "explicit_edit": "Obrigatório para alterar planeamento final aprovado.",
                }
            )
        if not reason:
            raise ValidationError(
                {
                    "detail": "Indique o motivo da alteração ao planeamento final aprovado.",
                    "reason": "O motivo da alteração é obrigatório.",
                }
            )
    previous_snapshot = build_final_planning_snapshot(internship=internship)
    now = timezone.now()
    internship.title = _trim(title)
    internship.description = _trim(description)
    internship.location = location_label
    internship.slots = max(int(slots or 1), 1)
    internship.suggested_start_date = final_start_date
    internship.suggested_end_date = final_end_date
    internship.suggested_weekdays = final_weekdays or []
    internship.suggested_time_start = final_time_start
    internship.suggested_time_end = final_time_end
    internship.suggested_break_minutes = int(final_break_minutes or 0)
    internship.suggested_total_minutes = daily_minutes
    internship.final_start_date = final_start_date
    internship.final_end_date = final_end_date
    internship.final_weekdays = final_weekdays or []
    internship.final_time_start = final_time_start
    internship.final_time_end = final_time_end
    internship.final_break_minutes = int(final_break_minutes or 0)
    internship.final_total_minutes = daily_minutes
    internship.required_total_minutes = required_total_minutes
    internship.planned_start_date = final_start_date
    internship.finalized_by = actor
    internship.finalized_at = now
    if not internship.final_planning_approved_at:
        internship.final_planning_approved_at = now
        internship.final_planning_approved_by = actor
    if was_locked and planning_changed:
        internship.final_planning_last_changed_at = now
        internship.final_planning_last_changed_by = actor
    internship.final_planning_locked = True
    internship.updated_by = actor
    internship.save()
    if final_days is not None:
        replace_internship_schedule_days(internship, InternshipScheduleDay.PHASE_FINAL, final_days)
        replace_internship_schedule_days(internship, InternshipScheduleDay.PHASE_SUGGESTED, final_days)
    if was_locked and planning_changed:
        FinalPlanningRevision.objects.create(
            internship=internship,
            changed_by=actor,
            changed_at=now,
            reason=reason,
            previous_values=previous_snapshot,
            new_values=build_final_planning_snapshot(internship=internship),
            revision_number=FinalPlanningRevision.objects.filter(internship=internship).count() + 1,
        )

    domain_audit.log(
        "school_internship_opportunity_updated",
        actor=actor,
        entity=internship,
        school_year=internship.school_year,
        course=internship.course,
        metadata={
            "company_id": company.id,
            "company_uuid": str(company.uuid),
            "internship_id": str(internship.id),
            "company_location_id": getattr(location_obj, "id", None),
            "created_by_context": getattr(internship, "created_by_context", ""),
            "source": internship.source,
        },
    )
    return internship


@transaction.atomic
def create_school_internship_opportunity(
    *,
    actor,
    company: CompanyProfile,
    acting_context: str,
    school_year: SchoolYear,
    course: Course,
    title: str,
    description: str,
    location: str,
    company_location: CompanyLocation | None = None,
    slots: int = 1,
    final_start_date=None,
    final_end_date=None,
    final_weekdays=None,
    final_days=None,
    final_time_start=None,
    final_time_end=None,
    final_break_minutes: int = 0,
    required_total_minutes: int | None = None,
) -> Internship:
    """Create an Internship in ACTIVE status, ready to receive assignments later.

    Used by the school (DC / Super DC) to create operational opportunities for a
    company without going through the company's draft → submitted → approved flow.
    No InternshipAssignment is created here — that happens when a student is
    placed (see ``assign_student_to_school_internship``).
    """
    if company.status != CompanyProfile.STATUS_APPROVED:
        raise ValidationError({"company": "A empresa tem de estar aprovada para receber colocações."})
    if not company_course_allowed(company=company, course=course, school_year=school_year):
        raise ValidationError({"course": "Curso não autorizado para esta empresa."})

    location_obj = _validate_company_location(company=company, location=company_location)
    location_label = _trim(location) or (location_obj.name if location_obj else _company_label(company))

    now = timezone.now()
    daily_minutes = compute_daily_minutes(
        time_start=final_time_start,
        time_end=final_time_end,
        break_minutes=final_break_minutes,
    )
    internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        title=_trim(title),
        description=_trim(description),
        location=location_label,
        status=Internship.STATUS_ACTIVE,
        slots=max(int(slots or 1), 1),
        created_by=actor,
        updated_by=actor,
        created_on_behalf_of_company=False,
        created_by_context=acting_context,
        source=_source_for_context(acting_context),
        suggested_start_date=final_start_date,
        suggested_end_date=final_end_date,
        suggested_weekdays=final_weekdays or [],
        suggested_time_start=final_time_start,
        suggested_time_end=final_time_end,
        suggested_break_minutes=int(final_break_minutes or 0),
        suggested_total_minutes=daily_minutes,
        final_start_date=final_start_date,
        final_end_date=final_end_date,
        final_weekdays=final_weekdays or [],
        final_time_start=final_time_start,
        final_time_end=final_time_end,
        final_break_minutes=int(final_break_minutes or 0),
        final_total_minutes=daily_minutes,
        required_total_minutes=required_total_minutes,
        planned_start_date=final_start_date,
        finalized_by=actor,
        finalized_at=now,
        final_planning_locked=True,
        final_planning_approved_at=now,
        final_planning_approved_by=actor,
        approved_at=now,
        activated_at=now,
    )
    if final_days:
        replace_internship_schedule_days(internship, InternshipScheduleDay.PHASE_FINAL, final_days)
        replace_internship_schedule_days(internship, InternshipScheduleDay.PHASE_SUGGESTED, final_days)

    domain_audit.log(
        "school_internship_opportunity_created",
        actor=actor,
        entity=internship,
        school_year=school_year,
        course=course,
        metadata={
            "company_id": company.id,
            "company_uuid": str(company.uuid),
            "internship_id": str(internship.id),
            "company_location_id": getattr(location_obj, "id", None),
            "created_by_context": acting_context,
            "source": internship.source,
        },
    )
    return internship


@transaction.atomic
def assign_student_to_school_internship(
    *,
    actor,
    internship: Internship,
    student,
    company_location: CompanyLocation | None = None,
    company_tutor: CompanyTutor | None = None,
    note: str = "",
) -> InternshipAssignment:
    """Place a student on a school-managed internship opportunity.

    Creates an ``InternshipAssignment`` directly in ``ACCEPTED`` state — the
    school has already decided the placement, there is no propose/accept
    handshake with the company.
    """
    company = internship.company
    course = internship.course
    school_year = internship.school_year

    enrollment = _resolve_enrollment(student=student, course=course, school_year=school_year)
    if InternshipAssignment.objects.filter(
        enrollment=enrollment,
        status__in=InternshipAssignment.ACTIVE_STATES,
    ).exists():
        raise ValidationError({"student_id": "Este aluno já tem uma colocação ativa."})

    # A oportunidade só aceita um novo aluno enquanto houver vagas livres. Conta
    # apenas as atribuições que ocupam vaga — desistências/cancelamentos/
    # interrupções já libertaram a sua vaga e não bloqueiam novas colocações.
    occupied = InternshipAssignment.objects.filter(
        internship=internship,
        status__in=InternshipAssignment.SLOT_OCCUPYING_STATUSES,
    ).count()
    if occupied >= (internship.slots or 0):
        raise ValidationError({"student_id": "Esta oportunidade já não tem vagas disponíveis."})

    location_obj = _validate_company_location(
        company=company,
        location=company_location or getattr(internship, "company_location", None),
    )
    tutor_obj = _validate_company_tutor(company=company, tutor=company_tutor)
    _ensure_school_internship_active(internship=internship, actor=actor)

    now = timezone.now()
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_ACCEPTED,
        proposed_by=actor,
        proposed_at=now,
        responded_at=now,
        note=_trim(note) or "",
        company_tutor=tutor_obj.user if tutor_obj else None,
        company_location=location_obj,
    )
    sync_assignment_operational_state(assignment, save=True)
    domain_audit.log(
        "school_managed_assignment_created",
        actor=actor,
        entity=assignment,
        school_year=school_year,
        course=course,
        metadata={
            "company_id": company.id,
            "company_uuid": str(company.uuid),
            "internship_id": str(internship.id),
            "student_id": student.id,
            "company_location_id": getattr(location_obj, "id", None),
            "company_tutor_id": getattr(tutor_obj, "id", None),
            "created_by_context": getattr(internship, "created_by_context", ""),
            "source": internship.source,
        },
    )
    return assignment


@transaction.atomic
def create_school_managed_assignment(
    *,
    actor,
    company: CompanyProfile,
    acting_context: str,
    school_year: SchoolYear,
    course: Course,
    student,
    title: str,
    description: str,
    location: str,
    company_location: CompanyLocation | None = None,
    company_tutor: CompanyTutor | None = None,
    slots: int = 1,
    final_start_date=None,
    final_end_date=None,
    final_weekdays=None,
    final_days=None,
    final_time_start=None,
    final_time_end=None,
    final_break_minutes: int = 0,
    required_total_minutes: int | None = None,
    note: str = "",
) -> InternshipAssignment:
    """Create opportunity + assignment in a single operation.

    Thin wrapper around :func:`create_school_internship_opportunity` and
    :func:`assign_student_to_school_internship`, used by the "create and place
    student now" path. Both halves can also be called separately.
    """
    internship = create_school_internship_opportunity(
        actor=actor,
        company=company,
        acting_context=acting_context,
        school_year=school_year,
        course=course,
        title=title,
        description=description,
        location=location,
        company_location=company_location,
        slots=slots,
        final_start_date=final_start_date,
        final_end_date=final_end_date,
        final_weekdays=final_weekdays,
        final_days=final_days,
        final_time_start=final_time_start,
        final_time_end=final_time_end,
        final_break_minutes=final_break_minutes,
        required_total_minutes=required_total_minutes,
    )
    return assign_student_to_school_internship(
        actor=actor,
        internship=internship,
        student=student,
        company_location=company_location,
        company_tutor=company_tutor,
        note=note,
    )
