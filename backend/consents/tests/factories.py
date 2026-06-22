"""Shared builders for consent tests."""

from __future__ import annotations

from django.core.files.uploadedfile import SimpleUploadedFile

from consents.constants import (
    CODE_ADULT_PLATFORM_USAGE_CONSENT,
    CODE_STUDENT_GUARDIAN_AUTHORIZATION,
)
from consents.models import ConsentDocument
from users.models import User

ADULT_ROLES_LIST = [
    "director",
    "super_director",
    "company",
    "company_tutor",
    "platform_admin",
]


def make_user(username: str, email: str, role: str, **extra) -> User:
    return User.objects.create_user(
        username=username,
        email=email,
        role=role,
        password="pass12345",
        **extra,
    )


def make_adult_required_consent(version: str = "1.0", **overrides) -> ConsentDocument:
    defaults = {
        "code": CODE_ADULT_PLATFORM_USAGE_CONSENT,
        "title": "Consentimento de utilização da plataforma",
        "description": "Descrição do consentimento.",
        "content": "Conteúdo integral do consentimento.",
        "version": version,
        "applies_to_roles": list(ADULT_ROLES_LIST),
        "is_active": True,
        "is_required": True,
    }
    defaults.update(overrides)
    return ConsentDocument.objects.create(**defaults)


def make_guardian_document(version: str = "1.0", **overrides) -> ConsentDocument:
    defaults = {
        "code": CODE_STUDENT_GUARDIAN_AUTHORIZATION,
        "title": "Autorização do Encarregado de Educação",
        "description": "Autorização parental para investigação.",
        "content": "Conteúdo do documento de autorização.",
        "version": version,
        "applies_to_roles": ["student"],
        "is_active": True,
        # Even if marked required, students are never blocked.
        "is_required": False,
    }
    defaults.update(overrides)
    return ConsentDocument.objects.create(**defaults)


def valid_pdf(name: str = "autorizacao.pdf") -> SimpleUploadedFile:
    return SimpleUploadedFile(name, b"%PDF-1.4\n% valid pdf content", content_type="application/pdf")


def bogus_executable(name: str = "malware.pdf") -> SimpleUploadedFile:
    # Declared as PDF but the bytes are an ELF executable header.
    return SimpleUploadedFile(name, b"\x7fELF\x02\x01\x01\x00 not a pdf", content_type="application/pdf")
