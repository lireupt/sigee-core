"""Helpers for safe email-based identity resolution.

The system still contains legacy duplicate emails in production-like datasets,
so any authentication or account-linking flow that resolves users by email must
be explicit about ambiguity instead of silently picking the first row.
"""

from dataclasses import dataclass

from django.contrib.auth import get_user_model


@dataclass
class EmailIdentityConflict:
    email: str
    user_count: int
    active_count: int


def normalize_email(email: str | None) -> str:
    return (email or "").strip().lower()


def users_for_email(email: str):
    user_model = get_user_model()
    normalized = normalize_email(email)
    if not normalized:
        return user_model.objects.none()
    return user_model.objects.filter(email__iexact=normalized).order_by("id")


def email_conflict(email: str) -> EmailIdentityConflict | None:
    users = list(users_for_email(email))
    if len(users) <= 1:
        return None
    return EmailIdentityConflict(
        email=normalize_email(email),
        user_count=len(users),
        active_count=sum(1 for user in users if user.is_active),
    )


def has_duplicate_email_users(email: str) -> bool:
    return email_conflict(email) is not None


def get_unique_user_by_email(email: str, *, for_update: bool = False):
    qs = users_for_email(email)
    if for_update:
        qs = qs.select_for_update()
    users = list(qs[:2])
    if len(users) == 1:
        return users[0]
    return None
