import re

from core.institution.config import extract_student_process_number_from_email


class _StudentEmailPattern:
    def match(self, email: str):
        from core.institution.config import get_student_email_pattern

        return get_student_email_pattern().match(email)


STUDENT_EMAIL_RE = _StudentEmailPattern()


def extract_process_number(email: str) -> str:
    return extract_student_process_number_from_email(email)


def _candidate_prefixes(*, email: str = "", process_number: str = "") -> set[str]:
    candidates = set()
    process = str(process_number or "").strip()
    if process and process.isdigit():
        candidates.add(process.lower())
        candidates.add(f"a{process}".lower())

    local_part = ""
    if email and "@" in email:
        local_part = email.split("@", 1)[0].strip().lower()
    if local_part and re.fullmatch(r"a\d+", local_part):
        candidates.add(local_part)
        candidates.add(local_part[1:])
    return candidates


def clean_student_display_name(display_name: str, *, email: str = "", process_number: str = "") -> str:
    """Remove only clear student account/process prefixes from display names."""
    name = " ".join(str(display_name or "").strip().split())
    if not name:
        return ""

    candidates = _candidate_prefixes(email=email, process_number=process_number)
    first, separator, rest = name.partition(" ")
    if separator and first.strip().lower() in candidates and rest.strip():
        return " ".join(rest.strip().split())
    return name


def normalize_student_display_name(display_name: str, *, email: str = "", process_number: str = "") -> str:
    return clean_student_display_name(display_name, email=email, process_number=process_number)
