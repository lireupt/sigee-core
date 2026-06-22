from __future__ import annotations

import uuid
from pathlib import Path

from django.conf import settings
from django.db import models
from django.utils import timezone

from .constants import ADULT_ROLES


def student_research_consent_upload_to(instance, filename):
    """Randomised storage path for the signed guardian authorization file."""
    suffix = Path(filename or "").suffix.lower() or ".pdf"
    student_id = getattr(instance, "student_id", None) or "unknown"
    return f"student_research_consents/{student_id}/{uuid.uuid4().hex}{suffix}"


class ConsentDocument(models.Model):
    """A versioned consent text applicable to one or more roles.

    Only documents that apply to at least one *adult* role may block access
    (``is_required`` is honoured for blocking only for adults). Documents that
    apply solely to students are informative/documental in this phase.
    """

    code = models.CharField(max_length=64, db_index=True)
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    content = models.TextField(blank=True, default="")
    version = models.CharField(max_length=32, default="1.0")
    # List of ``User.role`` strings this document applies to.
    applies_to_roles = models.JSONField(default=list, blank=True)
    is_active = models.BooleanField(default=True)
    is_required = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["code", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["code", "version"],
                name="uniq_consent_document_code_version",
            ),
        ]
        indexes = [
            models.Index(fields=["code", "is_active"]),
            models.Index(fields=["is_active", "is_required"]),
        ]

    def __str__(self):
        state = "active" if self.is_active else "inactive"
        return f"{self.code} v{self.version} ({state})"

    @property
    def applies_to_adults(self) -> bool:
        roles = self.applies_to_roles or []
        return any(role in ADULT_ROLES for role in roles)

    def applies_to_role(self, role: str | None) -> bool:
        return bool(role) and role in (self.applies_to_roles or [])

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        # Guarantee a single active version per code: activating this row
        # deactivates the previous active versions, which is what makes an
        # already-accepted consent re-appear as pending for adults.
        if self.is_active:
            (
                ConsentDocument.objects.filter(code=self.code, is_active=True)
                .exclude(pk=self.pk)
                .update(is_active=False, updated_at=timezone.now())
            )


class UserConsentAcceptance(models.Model):
    """An adult's acceptance of a specific :class:`ConsentDocument` version."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="consent_acceptances",
    )
    consent_document = models.ForeignKey(
        "consents.ConsentDocument",
        on_delete=models.CASCADE,
        related_name="acceptances",
    )
    accepted_at = models.DateTimeField(default=timezone.now)
    accepted_ip = models.GenericIPAddressField(null=True, blank=True)
    accepted_user_agent = models.TextField(blank=True, default="")
    revoked_at = models.DateTimeField(null=True, blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-accepted_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "consent_document"],
                name="uniq_user_consent_acceptance",
            ),
        ]
        indexes = [
            models.Index(fields=["user", "revoked_at"]),
        ]

    def __str__(self):
        return f"{self.user_id} -> {self.consent_document_id}"

    @property
    def is_active(self) -> bool:
        return self.revoked_at is None


class StudentResearchConsent(models.Model):
    """Documental record of a student's guardian authorization.

    This model *never* blocks a student's access. It exists so the course
    director / super director can register the signed authorization provided
    by the guardian (Encarregado de Educação) in a future phase.
    """

    STATUS_PENDING = "pending"
    STATUS_COLLECTED = "collected"
    STATUS_REVOKED = "revoked"
    STATUS_NOT_REQUIRED = "not_required"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pendente"),
        (STATUS_COLLECTED, "Recolhida"),
        (STATUS_REVOKED, "Revogada"),
        (STATUS_NOT_REQUIRED, "Não aplicável"),
    ]

    METHOD_PAPER_SIGNED = "paper_signed"
    METHOD_DIGITAL = "digital"
    METHOD_OTHER = "other"
    METHOD_CHOICES = [
        (METHOD_PAPER_SIGNED, "Documento assinado em papel"),
        (METHOD_DIGITAL, "Assinatura digital"),
        (METHOD_OTHER, "Outro"),
    ]

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="research_consents",
    )
    consent_document = models.ForeignKey(
        "consents.ConsentDocument",
        on_delete=models.PROTECT,
        related_name="student_research_consents",
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    guardian_name = models.CharField(max_length=255, blank=True, default="")
    guardian_email = models.EmailField(blank=True, default="")
    guardian_phone = models.CharField(max_length=30, blank=True, default="")
    consent_method = models.CharField(max_length=20, choices=METHOD_CHOICES, blank=True, default="")
    document_file = models.FileField(
        upload_to=student_research_consent_upload_to,
        null=True,
        blank=True,
    )
    collected_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="collected_student_research_consents",
    )
    collected_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["student", "consent_document"],
                name="uniq_student_research_consent",
            ),
        ]
        indexes = [
            models.Index(fields=["student", "status"]),
        ]

    def __str__(self):
        return f"{self.student_id} guardian-consent ({self.status})"
