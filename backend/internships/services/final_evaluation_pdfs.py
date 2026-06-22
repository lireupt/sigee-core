from __future__ import annotations

from decimal import Decimal

from internships.models import InternshipFinalEvaluation
from internships.services.daily_summary_reports import _format_pdf_datetime, _render_simple_pdf


CRITERIA_LABELS = [
    ("attendance_punctuality", "Assiduidade e pontualidade"),
    ("interpersonal_relationship", "Relacionamento interpessoal"),
    ("integration_company_culture", "Integração na cultura da empresa"),
    ("initiative", "Iniciativa"),
    ("technical_domain", "Domínio técnico"),
    ("rigor_quality", "Rigor e qualidade"),
    ("safety_rules", "Cumprimento de regras de segurança"),
    ("technical_competences", "Competências técnicas"),
    ("report", "Relatório/Sumário"),
]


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


def _course_label(assignment) -> str:
    course = getattr(getattr(assignment, "enrollment", None), "course", None)
    course = course or getattr(getattr(assignment, "internship", None), "course", None)
    return getattr(course, "name", "") or getattr(course, "code", "") or "Curso"


def _period_label(assignment) -> str:
    internship = getattr(assignment, "internship", None)
    start_date = getattr(internship, "final_start_date", None) or getattr(internship, "start_date", None)
    end_date = getattr(internship, "final_end_date", None) or getattr(internship, "end_date", None)
    start_label = start_date.strftime("%d/%m/%Y") if start_date else "-"
    end_label = end_date.strftime("%d/%m/%Y") if end_date else "-"
    return f"{start_label} a {end_label}"


def _grade(value) -> str:
    if value is None:
        return "-"
    if isinstance(value, Decimal):
        return f"{value:.2f}"
    return str(value)


def final_evaluation_pdf_filename(assignment) -> str:
    return f"avaliacao_final_{assignment.id}.pdf"


def build_final_evaluation_pdf(evaluation: InternshipFinalEvaluation) -> bytes:
    assignment = evaluation.assignment
    reviewed_by = getattr(evaluation, "reviewed_by", None)
    reviewed_by_label = ""
    if reviewed_by:
        reviewed_by_label = (reviewed_by.get_full_name() or "").strip() or reviewed_by.email or ""

    submitted_by = getattr(assignment, "company_evaluated_by", None)
    submitted_role = getattr(submitted_by, "role", None) if submitted_by else None
    if submitted_role == "company_tutor":
        submitter_label = (
            (submitted_by.get_full_name() or "").strip()
            or submitted_by.email
            or "Tutor da empresa"
        )
        submission_line = (
            f"Submetida pelo tutor {submitter_label} em: "
            f"{_format_pdf_datetime(evaluation.company_submitted_at)}"
        )
    else:
        submission_line = (
            f"Submetida pela empresa em: {_format_pdf_datetime(evaluation.company_submitted_at)}"
        )

    tutor_user = getattr(assignment, "company_tutor", None)
    location = getattr(assignment, "company_location", None)
    header_lines = [
        "Avaliação Final do Estágio",
        "",
        f"Aluno: {_student_label(assignment)}",
        f"Empresa: {_company_label(assignment)}",
    ]
    if location:
        header_lines.append(f"Unidade da empresa: {getattr(location, 'name', '') or '-'}")
    if tutor_user:
        tutor_label = (tutor_user.get_full_name() or "").strip() or tutor_user.email or "-"
        header_lines.append(f"Tutor responsável: {tutor_label}")
    header_lines.extend(
        [
            f"Curso: {_course_label(assignment)}",
            f"Período do estágio: {_period_label(assignment)}",
        ]
    )

    lines = header_lines + [
        "",
        "Identificação da avaliação",
        f"Tutor da empresa: {evaluation.tutor_name}",
        f"Contacto do tutor: {evaluation.tutor_phone or '-'}",
        f"Orientador: {evaluation.orientador_name or '-'}",
        submission_line,
        f"Finalizada em: {_format_pdf_datetime(evaluation.finalized_at)}",
        f"Finalizada por: {reviewed_by_label or '-'}",
        "",
        "Critérios e classificações",
    ]
    for field, label in CRITERIA_LABELS:
        lines.append(f"{label}: {getattr(evaluation, field)}")

    lines.extend(
        [
            "",
            "Resultados",
            f"Média atitudes: {_grade(evaluation.attitudes_average)}",
            f"Média conhecimentos/capacidades: {_grade(evaluation.knowledge_capabilities_average)}",
            f"Classificação final: {_grade(evaluation.final_grade)}",
            "",
            "Observações",
            evaluation.observations or "-",
        ]
    )
    return _render_simple_pdf(lines)
