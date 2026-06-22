from __future__ import annotations

from textwrap import wrap

from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

from internships.models import (
    GeneratedAssignmentDocument,
    InternshipAssignment,
    InternshipDailyLog,
    InternshipDailyLogEntry,
    InternshipExpectedDayException,
    InternshipExpectedLogDay,
)
from internships.services.daily_summary_reports import _format_pdf_datetime, _render_simple_pdf
from internships.services.expected_day_reconciliation import reconcile_expected_days_for_assignment
from internships.services.expected_days import count_expected_days
from core.institution import get_product_name


WEEKDAY_LABELS_PT = {
    0: "Seg",
    1: "Ter",
    2: "Qua",
    3: "Qui",
    4: "Sex",
    5: "Sab",
    6: "Dom",
}

FINAL_DAILY_LOG_MAP_ELIGIBLE_STATUSES = {
    InternshipAssignment.STATUS_COMPLETED,
    InternshipAssignment.STATUS_CLOSED_EARLY,
}

FINAL_DAILY_LOG_MAP_INELIGIBLE_MESSAGE = (
    "O mapa final dos sumários só pode ser gerado quando o estágio está concluído "
    "ou formalmente encerrado antecipadamente."
)


def _student_label(assignment) -> str:
    student = getattr(getattr(getattr(assignment, "enrollment", None), "student_profile", None), "user", None)
    if not student:
        return "Aluno"
    full_name = (student.get_full_name() or "").strip()
    return full_name or getattr(student, "email", "") or "Aluno"


def _company_label(assignment) -> str:
    company = getattr(getattr(assignment, "internship", None), "company", None)
    return (
        getattr(company, "trade_name", "")
        or getattr(company, "legal_name", "")
        or getattr(company, "nome_empresa", "")
        or "Empresa"
    )


def _tutor_label(assignment) -> str:
    tutor = getattr(assignment, "company_tutor", None)
    if not tutor:
        return ""
    full_name = (tutor.get_full_name() or "").strip()
    return full_name or getattr(tutor, "email", "") or ""


def _tutor_email(assignment) -> str:
    tutor = getattr(assignment, "company_tutor", None)
    return getattr(tutor, "email", "") if tutor else ""


def _location_label(assignment) -> str:
    location = getattr(assignment, "company_location", None)
    return getattr(location, "name", "") if location else ""


def _internship_period_label(assignment) -> str:
    internship = getattr(assignment, "internship", None)
    start_date = getattr(internship, "final_start_date", None) or getattr(internship, "start_date", None)
    end_date = getattr(internship, "final_end_date", None) or getattr(internship, "end_date", None)
    start_label = start_date.strftime("%d/%m/%Y") if start_date else "—"
    end_label = end_date.strftime("%d/%m/%Y") if end_date else "—"
    return f"{start_label} a {end_label}"


def ensure_assignment_is_eligible_for_final_daily_log_map(assignment):
    if assignment.status not in FINAL_DAILY_LOG_MAP_ELIGIBLE_STATUSES:
        raise ValueError(FINAL_DAILY_LOG_MAP_INELIGIBLE_MESSAGE)


def _canonical_rows(assignment):
    expected_days = list(
        assignment.expected_log_days.select_related("entry", "exception").order_by("expected_date", "id")
    )
    rows = []
    for item in expected_days:
        weekday_label = WEEKDAY_LABELS_PT.get(item.expected_date.weekday(), "—")
        if item.status == InternshipExpectedLogDay.STATUS_APPROVED and item.entry_id and item.entry.status == item.entry.STATUS_APPROVED:
            status_label = "Compensacao" if item.source_type == InternshipExpectedLogDay.SOURCE_COMPENSATION else "Validado"
            rows.append(
                {
                    "date": item.expected_date.strftime("%d/%m/%Y"),
                    "weekday": weekday_label,
                    "hours": int(item.entry.hours or 0),
                    "status_label": status_label,
                    "summary": item.entry.activities_summary or "—",
                    "notes": item.entry.observations_by_student or "",
                }
            )
            continue

        exception = getattr(item, "exception", None)
        if not exception or exception.status != InternshipExpectedDayException.STATUS_APPROVED:
            continue

        if item.status == InternshipExpectedLogDay.STATUS_EXCUSED:
            rows.append(
                {
                    "date": item.expected_date.strftime("%d/%m/%Y"),
                    "weekday": weekday_label,
                    "hours": 0,
                    "status_label": "Falta justificada",
                    "summary": "Ausência aprovada",
                    "notes": exception.director_decision_note or exception.student_note or "",
                }
            )
        elif item.status == InternshipExpectedLogDay.STATUS_NOT_REQUIRED:
            rows.append(
                {
                    "date": item.expected_date.strftime("%d/%m/%Y"),
                    "weekday": weekday_label,
                    "hours": 0,
                    "status_label": "Nao aplicavel",
                    "summary": "Dia dispensado",
                    "notes": exception.director_decision_note or exception.student_note or "",
                }
            )

    expected_entry_ids = {item.entry_id for item in expected_days if item.entry_id}
    extraordinary_entries = (
        assignment.daily_log_entries.filter(
            status=InternshipDailyLogEntry.STATUS_APPROVED,
            source_type=InternshipDailyLogEntry.SOURCE_EXTRAORDINARY,
        )
        .exclude(id__in=expected_entry_ids)
        .order_by("entry_date", "id")
    )
    for entry in extraordinary_entries:
        rows.append(
            {
                "date": entry.entry_date.strftime("%d/%m/%Y"),
                "weekday": WEEKDAY_LABELS_PT.get(entry.entry_date.weekday(), "—"),
                "hours": int(entry.hours or 0),
                "status_label": "Extraordinario",
                "summary": entry.activities_summary or "—",
                "notes": entry.extraordinary_reason or entry.observations_by_student or "",
            }
        )

    return rows, expected_days


def build_assignment_final_daily_log_map_context(assignment):
    ensure_assignment_is_eligible_for_final_daily_log_map(assignment)
    reconcile_expected_days_for_assignment(assignment)
    rows, expected_days = _canonical_rows(assignment)

    try:
        daily_log = assignment.daily_log
    except InternshipDailyLog.DoesNotExist:
        daily_log = None

    course = getattr(getattr(assignment, "enrollment", None), "course", None) or getattr(getattr(assignment, "internship", None), "course", None)
    school_year = getattr(getattr(assignment, "enrollment", None), "school_year", None)

    excused_days = sum(1 for item in expected_days if item.status == InternshipExpectedLogDay.STATUS_EXCUSED)
    not_required_days = sum(1 for item in expected_days if item.status == InternshipExpectedLogDay.STATUS_NOT_REQUIRED)
    approved_days = sum(1 for item in expected_days if item.status == InternshipExpectedLogDay.STATUS_APPROVED)

    return {
        "assignment_id": str(assignment.id),
        "student_name": _student_label(assignment),
        "course_name": getattr(course, "name", "") or "—",
        "school_year_code": getattr(school_year, "code", "") or "—",
        "company_name": _company_label(assignment),
        "company_location": _location_label(assignment),
        "company_tutor_name": _tutor_label(assignment),
        "company_tutor_email": _tutor_email(assignment),
        "internship_period": _internship_period_label(assignment),
        "generated_at": timezone.now(),
        "rows": rows,
        "totals": {
            "expected_days": count_expected_days(assignment),
            "approved_days": approved_days,
            "excused_days": excused_days,
            "not_required_days": not_required_days,
            "approved_hours": int(getattr(daily_log, "approved_hours", 0) or 0),
        },
    }


def _context_lines(context):
    lines = [
        f"{get_product_name()} - Escola Profissional",
        "Mapa final dos sumarios",
        "",
        f"Referencia da atribuicao: {context['assignment_id']}",
        f"Aluno: {context['student_name']}",
        f"Curso: {context['course_name']}",
        f"Ano letivo: {context['school_year_code']}",
        f"Empresa: {context['company_name']}",
    ]
    location = (context.get("company_location") or "").strip()
    if location:
        lines.append(f"Unidade da empresa: {location}")
    tutor_name = (context.get("company_tutor_name") or "").strip()
    if tutor_name:
        tutor_email = (context.get("company_tutor_email") or "").strip()
        if tutor_email:
            lines.append(f"Tutor da empresa: {tutor_name} ({tutor_email})")
        else:
            lines.append(f"Tutor da empresa: {tutor_name}")
    lines.extend(
        [
            f"Periodo de estagio: {context['internship_period']}",
            "",
            "Linhas canonicas finais",
            "Data | Dia | Horas | Estado | Sumario / Nota",
        ]
    )

    if context["rows"]:
        for row in context["rows"]:
            base = f"{row['date']} | {row['weekday']} | {row['hours']} h | {row['status_label']} | {row['summary']}"
            if row.get("notes"):
                base = f"{base} | {row['notes']}"
            for piece in wrap(base, width=100) or [""]:
                lines.append(piece)
    else:
        lines.append("Sem linhas canonicas finais para apresentar.")

    totals = context["totals"]
    lines.extend(
        [
            "",
            f"Total de dias esperados: {totals['expected_days']}",
            f"Total de dias aprovados: {totals['approved_days']}",
            f"Total de faltas justificadas: {totals['excused_days']}",
            f"Total de dias dispensados: {totals['not_required_days']}",
            f"Total de horas aprovadas: {totals['approved_hours']} h",
            "",
            f"Documento gerado em: {_format_pdf_datetime(context['generated_at'])}",
        ]
    )
    return lines


def final_daily_log_map_pdf_filename(assignment) -> str:
    return f"mapa_final_sumarios_{assignment.id}.pdf"


def build_assignment_final_daily_log_map_pdf(assignment):
    context = build_assignment_final_daily_log_map_context(assignment)
    return _render_simple_pdf(_context_lines(context))


def _generated_document_has_file(document) -> bool:
    file_field = getattr(document, "file", None)
    if not file_field or not getattr(file_field, "name", ""):
        return False
    return bool(file_field.storage.exists(file_field.name))


def get_or_create_assignment_final_daily_log_map_document(assignment, *, generated_by=None):
    ensure_assignment_is_eligible_for_final_daily_log_map(assignment)

    with transaction.atomic():
        locked_assignment = InternshipAssignment.objects.select_for_update().get(pk=assignment.pk)
        ensure_assignment_is_eligible_for_final_daily_log_map(locked_assignment)

        current_qs = GeneratedAssignmentDocument.objects.select_for_update().filter(
            assignment=locked_assignment,
            document_type=GeneratedAssignmentDocument.DocumentType.FINAL_DAILY_LOG_MAP,
            is_current=True,
        ).order_by("-generated_at", "-pk")

        current_document = current_qs.first()
        if current_document and _generated_document_has_file(current_document):
            current_qs.exclude(pk=current_document.pk).update(is_current=False)
            return current_document, False

        if current_document:
            current_qs.update(is_current=False)

        pdf_bytes = build_assignment_final_daily_log_map_pdf(locked_assignment)

        document = GeneratedAssignmentDocument(
            assignment=locked_assignment,
            document_type=GeneratedAssignmentDocument.DocumentType.FINAL_DAILY_LOG_MAP,
            generated_by=generated_by if getattr(generated_by, "is_authenticated", False) else None,
            source_status=locked_assignment.status,
            is_current=True,
        )
        document.file.save(
            final_daily_log_map_pdf_filename(locked_assignment),
            ContentFile(pdf_bytes),
            save=False,
        )
        document.save()
        return document, True
