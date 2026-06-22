"""
Centralised upload validation for SIGEE.

Every binary upload (logos, evidences, assignment documents, document templates,
final packages, etc.) goes through `validate_upload`. The validator runs four
checks in order — extension allow-list, declared MIME allow-list, magic-byte
prefix, and (when libmagic is available) libmagic-detected MIME — and rejects
mismatches between them. This catches files renamed to bypass extension or
client-declared MIME checks (e.g. a Windows executable saved as `report.pdf`
with `Content-Type: application/pdf`).

Error messages are in PT-PT and are surfaced verbatim to the frontend via DRF.
"""

from __future__ import annotations

import io
import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable
from uuid import uuid4

from rest_framework import serializers

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# libmagic loader — soft dependency.
#
# `python-magic` wraps the system libmagic shared library. If libmagic is not
# installed on the host (some minimal CI runners, dev macOS without brew, etc.)
# we still get a robust validator from the magic-byte prefix check; libmagic
# adds a second, more thorough layer. We import lazily and degrade gracefully.
# ---------------------------------------------------------------------------

_MAGIC_ENABLED_ENV = os.environ.get("SIGEE_DISABLE_LIBMAGIC", "").lower() in {"1", "true", "yes", "on"}
_magic_instance = None  # type: ignore[var-annotated]
_magic_lookup_done = False


def _get_magic():
    """Return a thread-safe libmagic detector, or None if unavailable."""
    global _magic_instance, _magic_lookup_done
    if _magic_lookup_done:
        return _magic_instance
    _magic_lookup_done = True
    if _MAGIC_ENABLED_ENV:
        logger.info("upload_security.libmagic_disabled_by_env")
        return None
    try:
        import magic  # type: ignore[import-not-found]

        _magic_instance = magic.Magic(mime=True)
    except Exception as exc:  # pragma: no cover - environment-dependent
        logger.warning("upload_security.libmagic_unavailable: %s", exc)
        _magic_instance = None
    return _magic_instance


def _detect_real_mime(payload: bytes) -> str | None:
    """Detect the real MIME of a byte payload via libmagic. Returns None on miss."""
    detector = _get_magic()
    if detector is None or not payload:
        return None
    try:
        return (detector.from_buffer(payload) or "").lower() or None
    except Exception as exc:  # pragma: no cover - libmagic edge case
        logger.warning("upload_security.libmagic_detect_failed: %s", exc)
        return None


# ---------------------------------------------------------------------------
# Limits, signatures, and allow-lists
# ---------------------------------------------------------------------------

# Default cap shared with internships/serializers.py — kept identical for
# backwards compatibility with existing callers.
MAX_UPLOAD_FILE_SIZE = 10 * 1024 * 1024
LOGO_MAX_FILE_SIZE = 5 * 1024 * 1024
HEADER_PEEK_BYTES = 4096  # enough for libmagic on Office/PDF/image headers

PDF_SIGNATURE = b"%PDF-"
JPEG_SIGNATURES = (b"\xff\xd8\xff",)
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
WEBP_RIFF_SIGNATURE = b"RIFF"
WEBP_FORMAT_SIGNATURE = b"WEBP"
ZIP_SIGNATURES = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")
OLE_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
SVG_HINTS = (b"<svg", b"<?xml")

# Suffixes that are flatly never accepted by SIGEE uploads, even if a caller
# specified a broader allow-list by mistake. These cover executables and
# scripts that have no business being stored as user documents.
NEVER_ALLOWED_SUFFIXES = frozenset({
    ".exe", ".dll", ".com", ".bat", ".cmd", ".ps1", ".vbs", ".js", ".jse",
    ".wsf", ".wsh", ".sh", ".php", ".phtml", ".py", ".pyc", ".rb",
    ".scr", ".msi", ".jar", ".apk", ".elf", ".so", ".dylib",
    ".htaccess", ".hta",
})


@dataclass(frozen=True)
class UploadKindSpec:
    """Declarative spec for a category of allowed uploads."""

    name: str
    suffixes: frozenset[str]
    declared_mimes: frozenset[str]
    real_mimes: frozenset[str]
    max_size: int = MAX_UPLOAD_FILE_SIZE


# Generic MIME types browsers attach when they don't know better. Allowing
# them only at the *declared* layer is safe because the magic-byte / libmagic
# layer still has to confirm the real type.
GENERIC_DECLARED_MIMES = frozenset({"", "application/octet-stream"})

DOCUMENT_KIND = UploadKindSpec(
    name="documento",
    suffixes=frozenset({".pdf", ".png", ".jpg", ".jpeg", ".webp"}),
    declared_mimes=frozenset({
        "application/pdf",
        "image/jpeg", "image/jpg", "image/pjpeg",
        "image/png",
        "image/webp",
    }),
    real_mimes=frozenset({
        "application/pdf",
        "image/jpeg", "image/png", "image/webp",
    }),
)

OFFICE_DOCUMENT_KIND = UploadKindSpec(
    name="documento",
    suffixes=frozenset({".pdf", ".png", ".jpg", ".jpeg", ".webp", ".doc", ".docx"}),
    declared_mimes=frozenset({
        "application/pdf",
        "image/jpeg", "image/jpg", "image/pjpeg",
        "image/png",
        "image/webp",
        "application/msword",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    }),
    real_mimes=frozenset({
        "application/pdf",
        "image/jpeg", "image/png", "image/webp",
        "application/msword",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        # libmagic often reports the underlying ZIP for .docx
        "application/zip",
        # libmagic on older systems reports CDF for legacy .doc
        "application/x-ole-storage",
        "application/CDFV2",
    }),
)

IMAGE_KIND = UploadKindSpec(
    name="imagem",
    suffixes=frozenset({".jpg", ".jpeg", ".png", ".webp"}),
    declared_mimes=frozenset({
        "image/jpeg", "image/jpg", "image/pjpeg",
        "image/png", "image/webp",
    }),
    real_mimes=frozenset({"image/jpeg", "image/png", "image/webp"}),
)

LOGO_KIND = UploadKindSpec(
    name="imagem",
    suffixes=frozenset({".jpg", ".jpeg", ".png", ".webp", ".svg"}),
    declared_mimes=frozenset({
        "image/jpeg", "image/jpg", "image/pjpeg",
        "image/png", "image/webp",
        "image/svg+xml",
    }),
    real_mimes=frozenset({
        "image/jpeg", "image/png", "image/webp", "image/svg+xml",
        "text/xml",  # libmagic occasionally reports SVG as text/xml
        "application/xml",
    }),
    max_size=LOGO_MAX_FILE_SIZE,
)


# ---------------------------------------------------------------------------
# Low-level helpers
# ---------------------------------------------------------------------------

def _peek(uploaded_file, length: int = HEADER_PEEK_BYTES) -> bytes:
    """
    Read up to `length` bytes from the start of `uploaded_file` without
    consuming it for the next reader. Always restores the original cursor.
    """
    if uploaded_file is None:
        return b""
    position = None
    try:
        position = uploaded_file.tell()
    except (AttributeError, OSError):
        position = None
    try:
        if hasattr(uploaded_file, "seek"):
            uploaded_file.seek(0)
        data = uploaded_file.read(length)
    finally:
        if position is not None and hasattr(uploaded_file, "seek"):
            try:
                uploaded_file.seek(position)
            except (AttributeError, OSError):
                pass
    return data or b""


def _suffix_of(uploaded_file) -> str:
    return Path(getattr(uploaded_file, "name", "") or "").suffix.lower()


def _declared_mime(uploaded_file) -> str:
    return (getattr(uploaded_file, "content_type", "") or "").lower()


def _signature_matches(suffix: str, header: bytes) -> bool:
    """Return True if `header` looks like the binary type implied by `suffix`."""
    if suffix == ".pdf":
        return header.startswith(PDF_SIGNATURE)
    if suffix in {".jpg", ".jpeg"}:
        return header.startswith(JPEG_SIGNATURES)
    if suffix == ".png":
        return header.startswith(PNG_SIGNATURE)
    if suffix == ".webp":
        return header[:4] == WEBP_RIFF_SIGNATURE and header[8:12] == WEBP_FORMAT_SIGNATURE
    if suffix == ".docx":
        return header.startswith(ZIP_SIGNATURES)
    if suffix == ".doc":
        return header.startswith(OLE_SIGNATURE)
    if suffix == ".svg":
        # SVG is text/XML — accept either the literal <svg root or a
        # leading XML declaration. libmagic does the deeper check.
        stripped = header.lstrip()
        return stripped.startswith(SVG_HINTS)
    return False


# ---------------------------------------------------------------------------
# Validation API
# ---------------------------------------------------------------------------

def validate_uploaded_file_size(uploaded_file, max_size: int = MAX_UPLOAD_FILE_SIZE):
    """
    Reject empty files and files above `max_size`. Returns the file on success.
    Kept as a standalone helper for callers that don't need the full pipeline.
    """
    if uploaded_file is None:
        return uploaded_file
    size = getattr(uploaded_file, "size", None)
    if size is not None and size <= 0:
        raise serializers.ValidationError("O ficheiro não pode estar vazio.")
    if size is not None and size > max_size:
        max_mb = max_size // (1024 * 1024)
        raise serializers.ValidationError(f"Ficheiro excede o limite de {max_mb} MB.")
    return uploaded_file


def validate_uploaded_file_signature(uploaded_file, suffix: str):
    """Magic-byte check. Kept as the legacy entry point used by callers."""
    header = _peek(uploaded_file, 16)
    if _signature_matches(suffix, header):
        return uploaded_file
    raise serializers.ValidationError("A assinatura do ficheiro não corresponde ao formato indicado.")


def validate_upload(uploaded_file, kind: UploadKindSpec, *, max_size: int | None = None):
    """
    Full pipeline: existence, emptiness, size, suffix, declared MIME,
    magic-byte signature, libmagic real MIME, executable veto.

    Raises `rest_framework.exceptions.ValidationError` with a PT-PT message
    on every failure. Returns the uploaded_file unchanged on success.
    """
    if uploaded_file is None:
        raise serializers.ValidationError("Selecione um ficheiro válido.")

    effective_max = max_size if max_size is not None else kind.max_size
    validate_uploaded_file_size(uploaded_file, max_size=effective_max)

    suffix = _suffix_of(uploaded_file)
    if not suffix:
        raise serializers.ValidationError(f"O ficheiro não tem extensão — formato de {kind.name} não suportado.")
    if suffix in NEVER_ALLOWED_SUFFIXES:
        raise serializers.ValidationError("Tipo de ficheiro não permitido por motivos de segurança.")
    if suffix not in kind.suffixes:
        raise serializers.ValidationError(f"Formato de {kind.name} não suportado.")

    declared = _declared_mime(uploaded_file)
    if declared and declared not in kind.declared_mimes and declared not in GENERIC_DECLARED_MIMES:
        raise serializers.ValidationError(f"Tipo MIME de {kind.name} inválido.")

    header = _peek(uploaded_file, HEADER_PEEK_BYTES)
    if not header:
        raise serializers.ValidationError("O ficheiro não pode estar vazio.")

    if not _signature_matches(suffix, header):
        raise serializers.ValidationError("A assinatura do ficheiro não corresponde ao formato indicado.")

    real_mime = _detect_real_mime(header)
    if real_mime is not None and real_mime not in kind.real_mimes:
        # libmagic spoke up and disagreed with the suffix/declared MIME.
        # We trust libmagic over the user-supplied metadata.
        logger.info(
            "upload_security.real_mime_rejected",
            extra={
                "event": "upload_security.real_mime_rejected",
                "suffix": suffix,
                "declared": declared or None,
                "real": real_mime,
                "kind": kind.name,
            },
        )
        raise serializers.ValidationError(
            f"Conteúdo do ficheiro não corresponde ao tipo declarado (detetado: {real_mime})."
        )

    return uploaded_file


# ---------------------------------------------------------------------------
# Convenience wrappers — match the historical call sites.
# ---------------------------------------------------------------------------

def validate_document_upload(value):
    """Documents = PDF / JPEG / PNG / WebP."""
    return validate_upload(value, DOCUMENT_KIND)


def validate_office_document_upload(value):
    """Office documents = PDF / images / DOC / DOCX."""
    return validate_upload(value, OFFICE_DOCUMENT_KIND)


def validate_image_upload(value):
    """Images = JPEG / PNG / WebP. No SVG (use logo helper for that)."""
    return validate_upload(value, IMAGE_KIND)


_SVG_DANGEROUS_TAGS = frozenset({
    "script", "use", "foreignObject", "animate", "set",
})
_SVG_EVENT_ATTR_RE = re.compile(r'^on\w+$', re.IGNORECASE)
_SVG_DANGEROUS_NAMESPACES = frozenset({
    "http://www.w3.org/1999/xlink",
    "http://www.w3.org/XML/1998/namespace",
})


def _sanitize_svg_bytes(raw: bytes) -> bytes:
    """
    Strip dangerous elements and attributes from SVG content.

    Uses defusedxml to prevent XXE, then walks all elements to remove
    <script>, <use>, event handlers (on*), and javascript: URIs.
    Falls back to rejecting the file if parsing fails.
    """
    try:
        import defusedxml.ElementTree as dET
        import xml.etree.ElementTree as ET
    except ImportError:  # pragma: no cover
        logger.warning("upload_security.defusedxml_unavailable — SVG sanitisation skipped")
        return raw

    try:
        root = dET.fromstring(raw)
    except Exception as exc:
        raise serializers.ValidationError(
            "Ficheiro SVG inválido ou malformado."
        ) from exc

    # Collect elements to remove (can't mutate tree while iterating).
    to_remove: list[tuple] = []
    for parent in root.iter():
        for child in list(parent):
            local = child.tag.split("}")[-1] if "}" in child.tag else child.tag
            if local.lower() in _SVG_DANGEROUS_TAGS:
                to_remove.append((parent, child))
                continue
            # Strip dangerous attributes in-place.
            bad_attrs = [
                attr for attr in list(child.attrib)
                if _SVG_EVENT_ATTR_RE.match(attr.split("}")[-1])
                or (child.attrib[attr] or "").strip().lower().startswith("javascript:")
            ]
            for attr in bad_attrs:
                del child.attrib[attr]

    for parent, child in to_remove:
        parent.remove(child)

    # Also clean the root element itself.
    bad_root_attrs = [
        attr for attr in list(root.attrib)
        if _SVG_EVENT_ATTR_RE.match(attr.split("}")[-1])
        or (root.attrib[attr] or "").strip().lower().startswith("javascript:")
    ]
    for attr in bad_root_attrs:
        del root.attrib[attr]

    return ET.tostring(root, encoding="unicode").encode("utf-8")


def validate_logo_upload(value):
    """
    Logos accept SVG in addition to raster formats, but cap at 5 MB. Returns
    the value with a fresh randomised filename to avoid path collisions and
    to strip any client-supplied filename metadata.
    """
    validate_upload(value, LOGO_KIND)
    suffix = _suffix_of(value)

    if suffix == ".svg":
        raw = value.read()
        clean = _sanitize_svg_bytes(raw)
        value.seek(0)
        value.truncate(0) if hasattr(value, "truncate") else None
        # Replace file content with the sanitised version.
        value.file = io.BytesIO(clean)
        value.size = len(clean)

    value.name = f"{uuid4().hex}{suffix}"
    return value


def validate_multiple_uploads(files: Iterable, kind: UploadKindSpec):
    """
    Run `validate_upload` on every element of `files`. If any single file is
    invalid the whole batch is rejected — never store a partial upload.
    """
    files = list(files or [])
    if not files:
        raise serializers.ValidationError("Selecione pelo menos um ficheiro.")
    for index, candidate in enumerate(files, start=1):
        try:
            validate_upload(candidate, kind)
        except serializers.ValidationError as exc:
            # Re-raise with a per-file index so the frontend can highlight which one.
            detail = exc.detail if hasattr(exc, "detail") else exc.args[0]
            raise serializers.ValidationError({f"file_{index}": detail}) from exc
    return files
