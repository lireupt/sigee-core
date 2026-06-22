from django.db.models import Q

from internships.models import (
    AssignmentDocument,
    DocumentTemplate,
    InternshipAssignment,
    InternshipDailyLogEntry,
    InternshipExpectedDayException,
    InternshipExpectedLogDay,
    InternshipFinalEvaluation,
)
from internships.services.expected_day_reconciliation import (
    count_missing_expected_days,
    reconcile_expected_days_for_assignment,
)
from internships.services.progress_metrics import assignment_progress_snapshot


COMPLETION_BLOCKED_MESSAGE = (
    "O estágio ainda não pode ser concluído. Existem horas/dias/sumários pendentes."
)
DOCUMENTS_COMPLETION_BLOCKED_MESSAGE = (
    "Não é possível concluir o estágio enquanto existirem documentos obrigatórios "
    "em falta ou não validados."
)


def _build_daily_logs_item(assignment):
    reconcile_expected_days_for_assignment(assignment)
    rows = assignment.expected_log_days.all()

    missing_count = count_missing_expected_days(assignment)
    pending_count = rows.filter(status=InternshipExpectedLogDay.STATUS_PENDING).count()
    submitted_entry_count = InternshipDailyLogEntry.objects.filter(
        assignment=assignment,
        status=InternshipDailyLogEntry.STATUS_SUBMITTED,
    ).count()
    approved_count = rows.filter(status=InternshipExpectedLogDay.STATUS_APPROVED).count()
    excused_count = rows.filter(status=InternshipExpectedLogDay.STATUS_EXCUSED).count()
    not_required_count = rows.filter(status=InternshipExpectedLogDay.STATUS_NOT_REQUIRED).count()
    blocking = missing_count > 0 or pending_count > 0 or submitted_entry_count > 0

    if blocking:
        status = "warning"
    else:
        status = "ok"

    detail = (
        f"{approved_count} aprovados, {submitted_entry_count} submetidos, "
        f"{pending_count} pendentes, {missing_count} em falta, "
        f"{excused_count} justificados e {not_required_count} não aplicáveis."
    )

    return {
        "key": "daily_logs",
        "label": "Sumários",
        "status": status,
        "detail": detail,
        "blocking": blocking,
    }


def _build_minimum_execution_item(assignment):
    progress = assignment_progress_snapshot(assignment)
    approved_minutes = int(progress["approved_minutes"] or 0)
    required_minutes = int(progress["required_minutes"] or 0)
    blocking = required_minutes <= 0 or approved_minutes < required_minutes

    if required_minutes <= 0:
        status = "warning"
        detail = "O estágio não tem um total mínimo de horas exigidas configurado."
    else:
        approved_hours, approved_remainder = divmod(approved_minutes, 60)
        required_hours, required_remainder = divmod(required_minutes, 60)
        status = "warning" if blocking else "ok"
        detail = (
            f"{approved_hours}h {approved_remainder}m aprovadas de "
            f"{required_hours}h {required_remainder}m exigidas."
        )

    return {
        "key": "minimum_execution",
        "label": "Execução mínima",
        "status": status,
        "detail": detail,
        "blocking": blocking,
        "approved_minutes": approved_minutes,
        "required_minutes": required_minutes,
    }


def _build_exceptions_item(assignment):
    exceptions = InternshipExpectedDayException.objects.filter(expected_day__assignment=assignment)
    total = exceptions.count()
    pending_count = exceptions.filter(status=InternshipExpectedDayException.STATUS_PENDING).count()
    rejected_count = exceptions.filter(status=InternshipExpectedDayException.STATUS_REJECTED).count()
    approved_count = exceptions.filter(status=InternshipExpectedDayException.STATUS_APPROVED).count()

    if total == 0:
        return {
            "key": "exceptions",
            "label": "Faltas e justificações",
            "status": "not_applicable",
            "detail": "Não existem faltas ou justificações registadas.",
            "blocking": False,
        }

    blocking = pending_count > 0
    if rejected_count > 0:
        status = "warning"
    elif blocking:
        status = "pending"
    else:
        status = "ok"

    detail = (
        f"{approved_count} aprovadas, {pending_count} pendentes e {rejected_count} rejeitadas."
    )

    return {
        "key": "exceptions",
        "label": "Faltas e justificações",
        "status": status,
        "detail": detail,
        "blocking": blocking,
    }


def _build_final_evaluation_item(assignment):
    try:
        evaluation = assignment.final_evaluation
    except InternshipFinalEvaluation.DoesNotExist:
        evaluation = None

    if evaluation is None:
        return {
            "key": "final_evaluation",
            "label": "Avaliação final",
            "status": "pending",
            "detail": "Ainda não existe avaliação final associada a esta atribuição.",
            "blocking": False,
        }

    if evaluation.status == InternshipFinalEvaluation.STATUS_FINALIZED:
        status = "ok"
        detail = "A avaliação final está finalizada."
    elif evaluation.status == InternshipFinalEvaluation.STATUS_DRAFT:
        status = "pending"
        detail = "A avaliação final existe, mas permanece em rascunho."
    else:
        status = "warning"
        detail = "A avaliação final existe, mas ainda não está finalizada."

    return {
        "key": "final_evaluation",
        "label": "Avaliação final",
        "status": status,
        "detail": detail,
        "blocking": False,
    }


def _build_documents_item(assignment):
    documents = AssignmentDocument.objects.filter(assignment=assignment)
    assignment_course_id = getattr(getattr(assignment, "enrollment", None), "course_id", None)
    assignment_school_year_id = getattr(getattr(assignment, "enrollment", None), "school_year_id", None)
    required_templates = list(
        DocumentTemplate.objects.filter(
            Q(course_id=assignment_course_id) | Q(course__isnull=True),
            Q(school_year_id=assignment_school_year_id) | Q(school_year__isnull=True),
            is_active=True,
            is_required=True,
        ).order_by("code", "name", "id")
    )
    required_template_ids = [template.id for template in required_templates]
    validated_template_ids = set(
        documents.filter(
            template_id__in=required_template_ids,
            status=AssignmentDocument.Status.VALIDATED,
        )
        .values_list("template_id", flat=True)
        .distinct()
    )
    document_status_summary = []
    for template in required_templates:
        template_documents = documents.filter(template_id=template.id)
        document_status_summary.append(
            {
                "id": template.id,
                "code": template.code,
                "name": template.name,
                "total": template_documents.count(),
                "uploaded": template_documents.filter(status=AssignmentDocument.Status.UPLOADED).count(),
                "validated": template_documents.filter(status=AssignmentDocument.Status.VALIDATED).count(),
                "rejected": template_documents.filter(status=AssignmentDocument.Status.REJECTED).count(),
            }
        )
    present_required = [
        {"id": template.id, "code": template.code, "name": template.name}
        for template in required_templates
        if template.id in validated_template_ids
    ]
    missing_required = [
        {"id": template.id, "code": template.code, "name": template.name}
        for template in required_templates
        if template.id not in validated_template_ids
    ]
    required_total = len(required_templates)
    present_required_count = len(present_required)
    missing_required_count = len(missing_required)
    blocking = missing_required_count > 0

    if required_total == 0:
        return {
            "key": "documents",
            "label": "Documentos",
            "status": "not_applicable",
            "detail": "Não existem documentos obrigatórios para esta atribuição.",
            "blocking": False,
            "required_total": required_total,
            "present_required_count": present_required_count,
            "missing_required_count": missing_required_count,
            "present_required": present_required,
            "missing_required": missing_required,
            "document_status_summary": document_status_summary,
        }

    if blocking:
        status = "warning"
    else:
        status = "ok"

    detail = f"{present_required_count} de {required_total} documentos obrigatórios validados."

    return {
        "key": "documents",
        "label": "Documentos",
        "status": status,
        "detail": detail,
        "blocking": blocking,
        "required_total": required_total,
        "present_required_count": present_required_count,
        "missing_required_count": missing_required_count,
        "present_required": present_required,
        "missing_required": missing_required,
        "document_status_summary": document_status_summary,
    }


def _build_assignment_state_item(assignment):
    if assignment.status == InternshipAssignment.STATUS_ACCEPTED:
        status = "ok"
        detail = "A atribuição está em curso e pode avançar para fecho formal se não existirem pendências operacionais."
        blocking = False
    elif assignment.status == InternshipAssignment.STATUS_CLOSED_EARLY:
        status = "ok"
        detail = "A atribuição foi encerrada antecipadamente com fecho formal."
        blocking = False
    elif assignment.status == InternshipAssignment.STATUS_COMPLETED:
        status = "ok"
        detail = "A atribuição já se encontra concluída."
        blocking = False
    else:
        status = "pending"
        detail = "A atribuição ainda não está num estado operacional elegível para conclusão."
        blocking = True

    return {
        "key": "assignment_state",
        "label": "Estado do estágio",
        "status": status,
        "detail": detail,
        "blocking": blocking,
    }


def build_assignment_completion_checklist(assignment):
    items = [
        _build_minimum_execution_item(assignment),
        _build_daily_logs_item(assignment),
        _build_exceptions_item(assignment),
        _build_final_evaluation_item(assignment),
        _build_documents_item(assignment),
        _build_assignment_state_item(assignment),
    ]
    return {
        "assignment_status": assignment.status,
        "can_complete_now": (
            assignment.status == InternshipAssignment.STATUS_ACCEPTED
            and not any(item["blocking"] for item in items)
        ),
        "items": items,
    }


def get_completion_checklist_blocking_items(assignment):
    checklist = build_assignment_completion_checklist(assignment)
    return checklist, [item for item in checklist["items"] if item["blocking"]]
