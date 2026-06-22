from __future__ import annotations

import logging

from users.models import SchoolResponsibility
from users.services.school_responsibilities import (
    get_effective_school_responsibilities,
    has_effective_school_responsibility,
)


logger = logging.getLogger(__name__)

DIRECTOR_CONTEXT = SchoolResponsibility.RESPONSIBILITY_DIRECTOR
SUPER_DIRECTOR_CONTEXT = SchoolResponsibility.RESPONSIBILITY_SUPER_DIRECTOR
SUPPORTED_ACTING_CONTEXTS = {
    DIRECTOR_CONTEXT,
    SUPER_DIRECTOR_CONTEXT,
}
ACTING_CONTEXT_HEADER = "X-Acting-Context"
_REQUEST_CACHE_ATTR = "_resolved_acting_context"


def normalize_acting_context(value) -> str | None:
    normalized = (value or "").strip().lower()
    if normalized in SUPPORTED_ACTING_CONTEXTS:
        return normalized
    return None


def derive_legacy_acting_context(user) -> str | None:
    role = getattr(user, "role", None)
    if role == "course_director":
        return DIRECTOR_CONTEXT
    return role if role in SUPPORTED_ACTING_CONTEXTS else None


def get_allowed_acting_contexts(user) -> set[str]:
    if not user or not getattr(user, "is_authenticated", False):
        return set()
    contexts = set(get_effective_school_responsibilities(user))
    legacy_context = derive_legacy_acting_context(user)
    if legacy_context:
        contexts.add(legacy_context)
    return contexts


def has_responsibility(user, context) -> bool:
    normalized = normalize_acting_context(context)
    if not normalized or not user or not getattr(user, "is_authenticated", False):
        return False
    if has_effective_school_responsibility(user, normalized):
        return True
    return derive_legacy_acting_context(user) == normalized


def get_request_acting_context(request, user=None) -> str | None:
    if request is None:
        return derive_legacy_acting_context(user)
    if hasattr(request, _REQUEST_CACHE_ATTR):
        return getattr(request, _REQUEST_CACHE_ATTR)

    resolved_user = user or getattr(request, "user", None)
    header_value = request.headers.get(ACTING_CONTEXT_HEADER) or request.META.get(f"HTTP_{ACTING_CONTEXT_HEADER.upper().replace('-', '_')}")
    requested_context = normalize_acting_context(header_value)

    if requested_context and has_responsibility(resolved_user, requested_context):
        logger.debug(
            "acting_context_resolved",
            extra={
                "event": "acting_context_resolved",
                "user_id": getattr(resolved_user, "id", None),
                "source": "header",
                "context": requested_context,
            },
        )
        setattr(request, _REQUEST_CACHE_ATTR, requested_context)
        return requested_context

    if header_value:
        logger.warning(
            "acting_context_invalid_or_unauthorized",
            extra={
                "event": "acting_context_invalid_or_unauthorized",
                "user_id": getattr(resolved_user, "id", None),
                "requested_context": str(header_value).strip().lower(),
            },
        )

    preferred_context = normalize_acting_context(getattr(resolved_user, "preferred_staff_context", None))
    if preferred_context and has_responsibility(resolved_user, preferred_context):
        logger.debug(
            "acting_context_resolved",
            extra={
                "event": "acting_context_resolved",
                "user_id": getattr(resolved_user, "id", None),
                "source": "preferred_staff_context",
                "context": preferred_context,
                "header_present": bool(header_value),
            },
        )
        setattr(request, _REQUEST_CACHE_ATTR, preferred_context)
        return preferred_context

    fallback_context = derive_legacy_acting_context(resolved_user)
    logger.debug(
        "acting_context_fallback_legacy_role",
        extra={
            "event": "acting_context_fallback_legacy_role",
            "user_id": getattr(resolved_user, "id", None),
            "context": fallback_context,
            "header_present": bool(header_value),
        },
    )
    setattr(request, _REQUEST_CACHE_ATTR, fallback_context)
    return fallback_context
