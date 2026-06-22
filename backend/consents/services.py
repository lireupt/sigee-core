"""Consent state resolution.

Central rule implemented here:

- Adults must accept the active, required, adult-applicable consent(s) before
  they can use the operational area. A new active version re-opens the
  requirement.
- Students are never blocked. Their guardian authorization is surfaced only as
  an informative status and managed by the school.
"""

from __future__ import annotations

from .constants import ADULT_ROLES, STUDENT_GUARDIAN_AUTHORIZATION_CODE, STUDENT_ROLES
from .models import ConsentDocument, StudentResearchConsent, UserConsentAcceptance

GUARDIAN_STATUS_TEXT = (
    "A autorização do Encarregado de Educação será gerida pela escola. "
    "Este estado não impede a utilização da plataforma."
)


def is_student_user(user) -> bool:
    return bool(user and getattr(user, "is_authenticated", False) and getattr(user, "role", None) in STUDENT_ROLES)


def is_adult_user(user) -> bool:
    """Adults are blockable identities.

    A student is never an adult for consent purposes, even if they happen to
    carry staff flags in some odd fixture — the student rule wins.
    """
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if is_student_user(user):
        return False
    if getattr(user, "is_staff", False) or getattr(user, "is_superuser", False):
        return True
    return getattr(user, "role", None) in ADULT_ROLES


def _adult_role_for(user) -> str | None:
    """The role used to match ``applies_to_roles`` for an adult user."""
    role = getattr(user, "role", None)
    if role in ADULT_ROLES:
        return role
    if getattr(user, "is_superuser", False) or getattr(user, "is_staff", False):
        return "platform_admin"
    return None


def active_required_adult_documents() -> list[ConsentDocument]:
    docs = ConsentDocument.objects.filter(is_active=True, is_required=True)
    return [doc for doc in docs if doc.applies_to_adults]


def pending_required_consents_for_user(user) -> list[ConsentDocument]:
    """Active+required adult documents the user has not yet accepted.

    Returns ``[]`` for students and non-adults so they are never blocked.
    """
    if not is_adult_user(user):
        return []
    role = _adult_role_for(user)
    if not role:
        return []

    accepted_ids = set(
        UserConsentAcceptance.objects.filter(
            user=user, revoked_at__isnull=True
        ).values_list("consent_document_id", flat=True)
    )

    pending = []
    for doc in active_required_adult_documents():
        if not doc.applies_to_role(role):
            continue
        if doc.id in accepted_ids:
            continue
        pending.append(doc)
    return pending


def serialize_pending_document(doc: ConsentDocument) -> dict:
    return {
        "id": doc.id,
        "code": doc.code,
        "title": doc.title,
        "description": doc.description,
        "content": doc.content,
        "version": doc.version,
    }


def resolve_student_guardian_status(student) -> str | None:
    """Return the guardian-authorization status for a student, or ``None``.

    ``None`` means "not applicable" (no record and no active authorization
    document). An existing record always wins. When an active authorization
    document exists but no record was created yet, the status is ``pending``.
    This value is purely informative and never blocks the student.
    """
    if not is_student_user(student):
        return None

    record = (
        StudentResearchConsent.objects.filter(
            student=student,
            consent_document__code=STUDENT_GUARDIAN_AUTHORIZATION_CODE,
        )
        .order_by("-updated_at")
        .first()
    )
    if record is not None:
        return record.status

    has_active_document = ConsentDocument.objects.filter(
        code=STUDENT_GUARDIAN_AUTHORIZATION_CODE, is_active=True
    ).exists()
    return StudentResearchConsent.STATUS_PENDING if has_active_document else None


def build_user_consent_state(user) -> dict:
    """Consent summary embedded in identity/context payloads.

    Shape is intentionally stable for both adults and students so the frontend
    can rely on the same keys regardless of role.
    """
    if is_student_user(user):
        return {
            "has_pending_required_consents": False,
            "pending_required_consents": [],
            "pending_required_consents_count": 0,
            "requires_consent_modal": False,
            "requires_blocking_modal": False,
            "can_access_operational_area": True,
            "student_guardian_consent_status": resolve_student_guardian_status(user),
        }

    if is_adult_user(user):
        pending = pending_required_consents_for_user(user)
        has_pending = bool(pending)
        return {
            "has_pending_required_consents": has_pending,
            "pending_required_consents": [serialize_pending_document(doc) for doc in pending],
            "pending_required_consents_count": len(pending),
            "requires_consent_modal": has_pending,
            "requires_blocking_modal": has_pending,
            "can_access_operational_area": not has_pending,
            "student_guardian_consent_status": None,
        }

    # Unknown / anonymous-like identities: never block.
    return {
        "has_pending_required_consents": False,
        "pending_required_consents": [],
        "pending_required_consents_count": 0,
        "requires_consent_modal": False,
        "requires_blocking_modal": False,
        "can_access_operational_area": True,
        "student_guardian_consent_status": None,
    }
