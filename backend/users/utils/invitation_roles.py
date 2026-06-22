import re

from core.institution.config import (
    format_student_email,
    get_director_email_pattern,
    get_student_email_pattern,
    get_technician_email_pattern,
)


ROLE_TARGET_ALIAS = {
    "director": "course_director",
    "course_director": "course_director",
    "super_director": "super_director",
    "student": "student",
    "company": "company",
    "staff_technician": "staff_technician",
    "company_tutor": "company_tutor",
}

TARGET_TO_ROLE = {
    "course_director": "director",
    "super_director": "super_director",
    "student": "student",
    "company": "company",
    "staff_technician": "staff_technician",
    "company_tutor": "company_tutor",
}

PROCESS_NUMBER_PATTERN = re.compile(r"^\d+$")


def normalize_target_role(role: str | None, target_role: str | None) -> str:
    raw = (target_role or role or "").strip().lower()
    return ROLE_TARGET_ALIAS.get(raw, raw)


def role_from_target(target_role: str) -> str:
    return TARGET_TO_ROLE.get(target_role, target_role)


def student_email_from_process_number(process_number: str | int | None) -> str:
    normalized = str(process_number or "").strip()
    if not PROCESS_NUMBER_PATTERN.match(normalized):
        return ""
    return format_student_email(normalized)


def is_valid_process_number(process_number: str | int | None) -> bool:
    return bool(PROCESS_NUMBER_PATTERN.match(str(process_number or "").strip()))


def normalize_email_for_target_role(email: str | None, target_role: str, process_number: str | int | None = None) -> str:
    if target_role == "student" and process_number not in {None, ""}:
        return student_email_from_process_number(process_number)
    return (email or "").strip().lower()


def validate_email_for_target_role(email: str, target_role: str) -> tuple[bool, str, str]:
    normalized = (email or "").strip().lower()
    if not normalized:
        return False, "invalid_email_pattern_for_role", "Email inválido."
    if target_role == "company":
        return True, "", ""
    if target_role == "company_tutor":
        # Tutors are external to the school. Any non-empty email is accepted;
        # the company is responsible for the email's legitimacy.
        return True, "", ""
    if target_role == "student":
        if not get_student_email_pattern().match(normalized):
            return False, "invalid_email_pattern_for_role", "Email inválido para aluno."
        return True, "", ""
    if target_role in {"course_director", "super_director"}:
        if not get_director_email_pattern().match(normalized):
            return False, "invalid_email_pattern_for_role", "Email institucional inválido para diretor."
        return True, "", ""
    if target_role == "staff_technician":
        if not get_technician_email_pattern().match(normalized):
            return False, "invalid_email_pattern_for_role", "Email institucional inválido para técnico."
        return True, "", ""
    return False, "invalid_email_pattern_for_role", "Email inválido."


def validate_legacy_email_for_target_role(email: str, target_role: str) -> tuple[bool, str, str]:
    normalized = (email or "").strip().lower()
    if not normalized:
        return False, "invalid_email_pattern_for_role", "Email inválido."
    if target_role == "staff_technician":
        if get_student_email_pattern().match(normalized):
            return False, "invalid_email_pattern_for_role", "Email institucional inválido para técnico."
        if get_technician_email_pattern().match(normalized) or get_director_email_pattern().match(normalized):
            return True, "", ""
        return False, "invalid_email_pattern_for_role", "Email institucional inválido para técnico."
    return validate_email_for_target_role(email, target_role)
