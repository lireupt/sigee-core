from __future__ import annotations

from datetime import datetime
from io import BytesIO
from math import ceil
from textwrap import wrap
from uuid import uuid4

from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

from internships.models import (
    InternshipAssignment,
    InternshipDailyLog,
    InternshipDailyLogEntry,
    InternshipDailySummaryReport,
)
from internships.services.progress_metrics import assignment_required_minutes
from core.institution import get_product_name


def get_daily_summary_report(assignment):
    try:
        return assignment.daily_summary_report
    except InternshipDailySummaryReport.DoesNotExist:
        return None


def get_or_build_daily_summary_report(assignment):
    report = get_daily_summary_report(assignment)
    if report is not None:
        return report
    return InternshipDailySummaryReport(
        assignment=assignment,
        status=InternshipDailySummaryReport.STATUS_DRAFT,
    )


def get_or_create_daily_summary_report(assignment):
    report = get_daily_summary_report(assignment)
    if report is not None:
        return report
    report, _created = InternshipDailySummaryReport.objects.get_or_create(assignment=assignment)
    return report


def _student_user(assignment):
    return getattr(getattr(getattr(assignment, "enrollment", None), "student_profile", None), "user", None)


def _assignment_daily_log(assignment):
    try:
        return assignment.daily_log
    except InternshipDailyLog.DoesNotExist:
        return None


def _approved_entries_queryset(assignment):
    return (
        InternshipDailyLogEntry.objects.filter(
            assignment=assignment,
            status=InternshipDailyLogEntry.STATUS_APPROVED,
        )
        .select_related("daily_log")
        .order_by("entry_date", "id")
    )


def _submitted_entries_queryset(assignment):
    return InternshipDailyLogEntry.objects.filter(
        assignment=assignment,
        status=InternshipDailyLogEntry.STATUS_SUBMITTED,
    )


def evaluate_daily_summary_report_readiness(assignment):
    reasons = []
    status_value = str(getattr(assignment, "status", "") or "").strip().lower()
    if status_value not in {
        InternshipAssignment.STATUS_ACCEPTED,
        InternshipAssignment.STATUS_COMPLETED,
    }:
        reasons.append("A atribuição não está num estado operacional válido para submissão.")

    daily_log = getattr(assignment, "daily_log", None)
    if daily_log is None:
        daily_log = _assignment_daily_log(assignment)
    if daily_log is None:
        reasons.append("Não existe um diário de estágio associado à atribuição.")
        return {
            "is_ready": False,
            "reasons": reasons,
            "required_hours": 0,
            "approved_hours": 0,
            "approved_entry_count": 0,
            "pending_review_count": 0,
        }

    required_minutes = int(assignment_required_minutes(assignment) or 0)
    required_hours = int(ceil(required_minutes / 60)) if required_minutes > 0 else 0
    approved_hours = int(getattr(daily_log, "approved_hours", 0) or 0)
    pending_review_count = _submitted_entries_queryset(assignment).count()
    approved_entry_count = _approved_entries_queryset(assignment).count()

    if required_hours <= 0:
        reasons.append("A atribuição não tem carga horária definida para submissão final.")
    if pending_review_count > 0:
        reasons.append("Existem sumários ainda submetidos e pendentes de revisão pela direção.")
    if approved_hours < required_hours:
        reasons.append(
            f"Faltam horas aprovadas para submeter o mapa final ({approved_hours}/{required_hours} h)."
        )
    if approved_entry_count <= 0:
        reasons.append("Não existem sumários aprovados para consolidar.")

    return {
        "is_ready": not reasons,
        "reasons": reasons,
        "required_hours": required_hours,
        "approved_hours": approved_hours,
        "approved_entry_count": approved_entry_count,
        "pending_review_count": pending_review_count,
    }


def build_daily_summary_report_snapshot(assignment):
    internship = assignment.internship
    daily_log = _assignment_daily_log(assignment)
    student = _student_user(assignment)
    company = internship.company
    school_year = assignment.enrollment.school_year
    entries = list(_approved_entries_queryset(assignment))

    rows = [
        {
            "entry_id": entry.id,
            "entry_date": entry.entry_date.isoformat(),
            "hours": int(entry.hours or 0),
            "source_type": entry.source_type,
            "extraordinary_reason": entry.extraordinary_reason or "",
            "activities_summary": entry.activities_summary,
            "observations_by_student": entry.observations_by_student or "",
        }
        for entry in entries
    ]

    return {
        "assignment_id": str(assignment.id),
        "assignment_status": assignment.status,
        "internship": {
            "id": str(internship.id),
            "title": internship.title,
            "location": internship.location,
            "start_date": internship.start_date.isoformat() if internship.start_date else None,
            "end_date": internship.end_date.isoformat() if internship.end_date else None,
        },
        "student": {
            "id": getattr(student, "id", None),
            "full_name": ((student.get_full_name() or "").strip() if student else "") or getattr(student, "email", "") or "Aluno",
            "email": getattr(student, "email", "") if student else "",
        },
        "company": {
            "id": getattr(company, "uuid", None) and str(company.uuid),
            "name": getattr(company, "trade_name", "") or getattr(company, "legal_name", "") or getattr(company, "nome_empresa", ""),
        },
        "course": {
            "id": internship.course_id,
            "name": getattr(internship.course, "name", ""),
            "code": getattr(internship.course, "code", ""),
        },
        "school_year": {
            "id": getattr(school_year, "id", None),
            "code": getattr(school_year, "code", ""),
        },
        "totals": {
            "approved_hours": int(getattr(daily_log, "approved_hours", 0) or 0),
            "required_hours": int(getattr(daily_log, "total_required_hours", 0) or 0),
            "entry_count": len(rows),
        },
        "rows": rows,
    }


def get_daily_summary_report_payload(report):
    readiness = evaluate_daily_summary_report_readiness(report.assignment)
    if report.snapshot_metadata and report.status != InternshipDailySummaryReport.STATUS_DRAFT:
        snapshot = report.snapshot_metadata
    else:
        snapshot = build_daily_summary_report_snapshot(report.assignment)
    return {
        "id": report.id,
        "status": report.status,
        "submitted_at": report.submitted_at,
        "reviewed_at": report.reviewed_at,
        "review_feedback": report.review_feedback,
        "generated_pdf_at": report.generated_pdf_at,
        "source_entry_count": report.source_entry_count or snapshot.get("totals", {}).get("entry_count", 0),
        "source_approved_hours": report.source_approved_hours or snapshot.get("totals", {}).get("approved_hours", 0),
        "pdf_url": report.generated_pdf.url if getattr(report, "generated_pdf", None) else "",
        "readiness": readiness,
        "snapshot": snapshot,
    }


def _pdf_escape(value):
    return str(value or "").replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _format_pdf_datetime(value):
    if not value:
        return "—"
    localized = timezone.localtime(value) if timezone.is_aware(value) else value
    return localized.strftime("%d/%m/%Y %H:%M")


def _snapshot_lines(snapshot, *, report):
    totals = snapshot.get("totals", {})
    internship = snapshot.get("internship", {})
    student = snapshot.get("student", {})
    company = snapshot.get("company", {})
    course = snapshot.get("course", {})
    school_year = snapshot.get("school_year", {})
    rows = snapshot.get("rows", [])

    lines = [
        f"{get_product_name()} - Escola Profissional",
        "Mapa Final dos Sumários",
        "",
        f"Estágio: {internship.get('title') or '—'}",
        f"Aluno: {student.get('full_name') or '—'}",
        f"Email: {student.get('email') or '—'}",
        f"Empresa: {company.get('name') or '—'}",
        f"Curso: {course.get('name') or '—'}",
        f"Ano letivo: {school_year.get('code') or '—'}",
        f"Período do estágio: {internship.get('start_date') or '—'} a {internship.get('end_date') or '—'}",
        "",
        "Sumários diários aprovados",
        "Data | Horas | Origem | Atividades realizadas | Observações do aluno",
    ]

    for row in rows:
        source = row.get("source_type") or "planned"
        source_label = "Compensacao" if source == "compensation" else "Extraordinario" if source == "extraordinary" else "Planeado"
        base = f"{row.get('entry_date') or '—'} | {row.get('hours') or 0} h | {source_label} | {row.get('activities_summary') or '—'}"
        if row.get("extraordinary_reason"):
            base = f"{base} | Motivo: {row.get('extraordinary_reason')}"
        if row.get("observations_by_student"):
            base = f"{base} | {row.get('observations_by_student')}"
        for piece in wrap(base, width=100) or [""]:
            lines.append(piece)

    lines.extend(
        [
            "",
            f"Total de horas aprovadas: {totals.get('approved_hours', 0)} h",
            f"Total de horas exigidas: {totals.get('required_hours', 0)} h",
            "",
            f"Submetido pelo aluno em: {_format_pdf_datetime(report.submitted_at)}",
        ]
    )
    if report.status == InternshipDailySummaryReport.STATUS_APPROVED:
        reviewer = getattr(report.reviewed_by, "get_full_name", None)
        reviewer_name = ((reviewer() or "").strip() if callable(reviewer) else "") or getattr(report.reviewed_by, "email", "") or "Direção de Curso"
        lines.extend(
            [
                f"Aprovado pela Direção de Curso em: {_format_pdf_datetime(report.reviewed_at)}",
                f"Revisor: {reviewer_name}",
            ]
        )
    lines.extend(
        [
            "",
            f"Documento gerado em: {_format_pdf_datetime(timezone.now())}",
        ]
    )
    return lines


def _render_simple_pdf(lines):
    page_width = 595
    page_height = 842
    margin_x = 40
    top_y = 800
    line_height = 14
    lines_per_page = 50

    pages = [lines[i:i + lines_per_page] for i in range(0, max(len(lines), 1), lines_per_page)] or [[]]
    objects = []

    def add_object(body):
        objects.append(body)
        return len(objects)

    font_obj = add_object("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    page_ids = []
    content_ids = []

    for page_lines in pages:
        content_parts = ["BT", f"/F1 10 Tf", f"{margin_x} {top_y} Td", f"{line_height} TL"]
        first = True
        for line in page_lines:
            escaped = _pdf_escape(line)
            if first:
                content_parts.append(f"({escaped}) Tj")
                first = False
            else:
                content_parts.append("T*")
                content_parts.append(f"({escaped}) Tj")
        content_parts.append("ET")
        content_stream = "\n".join(content_parts).encode("latin-1", "replace")
        content_id = add_object(f"<< /Length {len(content_stream)} >>\nstream\n{content_stream.decode('latin-1')}\nendstream")
        content_ids.append(content_id)
        page_ids.append(None)

    kids_refs = []
    pages_obj_id = add_object("<< /Type /Pages /Kids [] /Count 0 >>")

    for index, content_id in enumerate(content_ids):
        page_body = (
            f"<< /Type /Page /Parent {pages_obj_id} 0 R /MediaBox [0 0 {page_width} {page_height}] "
            f"/Resources << /Font << /F1 {font_obj} 0 R >> >> /Contents {content_id} 0 R >>"
        )
        page_id = add_object(page_body)
        page_ids[index] = page_id
        kids_refs.append(f"{page_id} 0 R")

    objects[pages_obj_id - 1] = f"<< /Type /Pages /Kids [{' '.join(kids_refs)}] /Count {len(page_ids)} >>"
    catalog_id = add_object(f"<< /Type /Catalog /Pages {pages_obj_id} 0 R >>")

    buffer = BytesIO()
    buffer.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for index, body in enumerate(objects, start=1):
        offsets.append(buffer.tell())
        buffer.write(f"{index} 0 obj\n{body}\nendobj\n".encode("latin-1", "replace"))
    xref_pos = buffer.tell()
    buffer.write(f"xref\n0 {len(objects) + 1}\n".encode("latin-1"))
    buffer.write(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        buffer.write(f"{offset:010d} 00000 n \n".encode("latin-1"))
    buffer.write(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF"
        ).encode("latin-1")
    )
    return buffer.getvalue()


def _pdf_filename(report):
    submitted_at = report.submitted_at or timezone.now()
    stamp = submitted_at.strftime("%Y%m%d%H%M%S")
    return f"daily_summary_report_{report.assignment_id}_{stamp}_{uuid4().hex[:8]}.pdf"


@transaction.atomic
def submit_daily_summary_report(report, *, actor):
    if report.status not in {
        InternshipDailySummaryReport.STATUS_DRAFT,
        InternshipDailySummaryReport.STATUS_NEEDS_CHANGES,
    }:
        return False, {
            "is_ready": False,
            "reasons": ["O mapa final só pode ser submetido a partir de rascunho ou após pedido de alterações."],
            "required_hours": 0,
            "approved_hours": 0,
            "approved_entry_count": 0,
            "pending_review_count": 0,
        }
    readiness = evaluate_daily_summary_report_readiness(report.assignment)
    if not readiness["is_ready"]:
        return False, readiness

    snapshot = build_daily_summary_report_snapshot(report.assignment)
    now = timezone.now()
    report.status = InternshipDailySummaryReport.STATUS_SUBMITTED
    report.submitted_at = now
    report.submitted_by = actor
    report.reviewed_at = None
    report.reviewed_by = None
    report.review_feedback = ""
    report.generated_pdf_at = now
    report.source_entry_count = int(snapshot.get("totals", {}).get("entry_count", 0) or 0)
    report.source_approved_hours = int(snapshot.get("totals", {}).get("approved_hours", 0) or 0)
    report.snapshot_metadata = {
        **snapshot,
        "submitted_at": now.isoformat(),
    }
    pdf_bytes = _render_simple_pdf(_snapshot_lines(report.snapshot_metadata, report=report))
    report.generated_pdf.save(_pdf_filename(report), ContentFile(pdf_bytes), save=False)
    report.save()
    return True, readiness


@transaction.atomic
def review_daily_summary_report(report, *, actor, decision, feedback=""):
    if report.status != InternshipDailySummaryReport.STATUS_SUBMITTED:
        raise ValueError("Only submitted reports can be reviewed.")

    now = timezone.now()
    report.status = (
        InternshipDailySummaryReport.STATUS_APPROVED
        if decision == "approved"
        else InternshipDailySummaryReport.STATUS_NEEDS_CHANGES
    )
    report.reviewed_at = now
    report.reviewed_by = actor
    report.review_feedback = feedback or ""
    if report.status == InternshipDailySummaryReport.STATUS_APPROVED and report.snapshot_metadata:
        report.snapshot_metadata = {
            **report.snapshot_metadata,
            "reviewed_at": now.isoformat(),
            "reviewed_by": getattr(actor, "email", "") or getattr(actor, "username", ""),
        }
        pdf_bytes = _render_simple_pdf(_snapshot_lines(report.snapshot_metadata, report=report))
        report.generated_pdf.save(_pdf_filename(report), ContentFile(pdf_bytes), save=False)
        report.generated_pdf_at = now
    report.save()
    return report
