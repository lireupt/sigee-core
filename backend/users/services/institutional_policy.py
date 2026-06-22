from __future__ import annotations

from core.institution.auth import get_allowed_email_domains, is_allowed_email_domain
from core.institution.config import (
    get_director_email_pattern,
    get_student_email_pattern,
    get_technician_email_pattern,
)


def get_auth_allowed_domains() -> list[str]:
    return get_allowed_email_domains()


def is_allowed_auth_domain(email: str) -> bool:
    return is_allowed_email_domain(email)


def is_allowed_school_email(email: str) -> bool:
    return is_allowed_auth_domain(email)


def matches_student_email(email: str) -> bool:
    return bool(email and get_student_email_pattern().match(email.strip().lower()))


def matches_director_email(email: str) -> bool:
    return bool(email and get_director_email_pattern().match(email.strip().lower()))


def matches_technician_email(email: str) -> bool:
    return bool(email and get_technician_email_pattern().match(email.strip().lower()))


def classify_institutional_email(email: str) -> str:
    if not is_allowed_school_email(email):
        return "external"
    if matches_student_email(email):
        return "student"
    if matches_director_email(email):
        return "director"
    if matches_technician_email(email):
        return "technician"
    return "institutional"
