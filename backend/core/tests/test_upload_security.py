"""
Unit + integration tests for the centralised upload validator
(`core.security.uploads`). They cover the seven concrete cases the security
review demanded: valid PDF, valid image, fake PDF with executable bytes,
fake JPEG bytes, empty file, MIME/extension mismatch, and a batched upload
where one file is bad must fail the whole batch.
"""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework import serializers as drf_serializers

from core.security.uploads import (
    DOCUMENT_KIND,
    IMAGE_KIND,
    LOGO_KIND,
    OFFICE_DOCUMENT_KIND,
    _detect_real_mime,
    _get_magic,
    validate_document_upload,
    validate_image_upload,
    validate_logo_upload,
    validate_multiple_uploads,
    validate_office_document_upload,
    validate_upload,
)

# ---------------------------------------------------------------------------
# Realistic byte fixtures for the formats we accept.
# ---------------------------------------------------------------------------

# A minimal PDF — header + EOF. libmagic accepts as application/pdf.
VALID_PDF = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n1 0 obj<</Type/Catalog>>endobj\n%%EOF\n"

# Minimal JPEG with SOI + APP0 + EOI. Real JPEG signature \xff\xd8\xff.
VALID_JPEG = (
    b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    b"\xff\xd9"
)

# Minimal but valid PNG: signature + IHDR + IDAT + IEND.
VALID_PNG = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
    b"\x00\x00\x00\rIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)

# Minimal WebP (RIFF...WEBP) header + VP8L payload stub.
VALID_WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8L\x18\x00\x00\x00\x2f\x00\x00\x00" + b"\x00" * 20


def _file(name: str, body: bytes, ctype: str = "application/octet-stream") -> SimpleUploadedFile:
    return SimpleUploadedFile(name, body, content_type=ctype)


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------

def test_valid_pdf_is_accepted():
    out = validate_document_upload(_file("relatorio.pdf", VALID_PDF, "application/pdf"))
    assert out is not None


def test_valid_jpeg_is_accepted():
    validate_document_upload(_file("foto.jpg", VALID_JPEG, "image/jpeg"))


def test_valid_png_is_accepted():
    validate_image_upload(_file("imagem.png", VALID_PNG, "image/png"))


def test_valid_webp_is_accepted():
    validate_image_upload(_file("imagem.webp", VALID_WEBP, "image/webp"))


# ---------------------------------------------------------------------------
# Rejection cases — the whole point of the validator
# ---------------------------------------------------------------------------

def test_pdf_extension_with_executable_payload_is_rejected():
    # Classic threat: rename a Windows PE to .pdf so the upload looks innocuous.
    bad = _file("renamed.pdf", b"MZ\x90\x00\x03\x00\x00\x00", "application/pdf")
    with pytest.raises(drf_serializers.ValidationError) as exc:
        validate_document_upload(bad)
    assert "assinatura" in str(exc.value).lower()


def test_jpg_extension_with_random_bytes_is_rejected():
    bad = _file("foto.jpg", b"not-an-image-at-all", "image/jpeg")
    with pytest.raises(drf_serializers.ValidationError):
        validate_document_upload(bad)


def test_empty_file_is_rejected():
    empty = _file("vazio.pdf", b"", "application/pdf")
    with pytest.raises(drf_serializers.ValidationError) as exc:
        validate_document_upload(empty)
    assert "vazio" in str(exc.value).lower()


def test_correct_mime_but_wrong_extension_is_rejected():
    # Browser sends Content-Type: application/pdf but filename ends in .jpg —
    # the suffix is what gets stored, so reject the mismatch.
    bad = _file("documento.jpg", VALID_PDF, "application/pdf")
    with pytest.raises(drf_serializers.ValidationError):
        validate_document_upload(bad)


def test_unknown_extension_is_rejected():
    bad = _file("script.exe", b"MZ\x90\x00", "application/octet-stream")
    with pytest.raises(drf_serializers.ValidationError) as exc:
        validate_document_upload(bad)
    # Should hit either the never-allowed suffix list or the unsupported format guard.
    msg = str(exc.value).lower()
    assert "permitido" in msg or "suportado" in msg


def test_oversize_file_is_rejected():
    # 11 MB of PDF body — exceeds the 10 MB document cap.
    oversize = _file("grande.pdf", VALID_PDF + b"x" * (11 * 1024 * 1024), "application/pdf")
    with pytest.raises(drf_serializers.ValidationError) as exc:
        validate_document_upload(oversize)
    assert "limite" in str(exc.value).lower()


def test_declared_mime_not_in_allowlist_is_rejected():
    # Signature is a valid PDF, but the declared MIME says video — reject.
    bad = _file("relatorio.pdf", VALID_PDF, "video/mp4")
    with pytest.raises(drf_serializers.ValidationError):
        validate_document_upload(bad)


# ---------------------------------------------------------------------------
# libmagic-specific cross-check
# ---------------------------------------------------------------------------

def test_libmagic_detects_real_mime_when_available():
    if _get_magic() is None:
        pytest.skip("libmagic not installed in this environment")
    assert _detect_real_mime(VALID_PDF) == "application/pdf"
    assert _detect_real_mime(VALID_JPEG) == "image/jpeg"
    assert _detect_real_mime(VALID_PNG) == "image/png"


def test_libmagic_classifies_executable_bytes_as_non_image():
    if _get_magic() is None:
        pytest.skip("libmagic not installed in this environment")
    # The prefix-signature guard already rejects MZ-as-JPEG before libmagic
    # gets a turn. Here we lock in that libmagic *also* doesn't mistake
    # a Windows PE for an image — a belt-and-braces backstop for the
    # signature check.
    real = _detect_real_mime(b"MZ\x90\x00\x03\x00\x00\x00\x04\x00\x00\x00")
    assert real is None or not real.startswith("image/")


# ---------------------------------------------------------------------------
# Office documents
# ---------------------------------------------------------------------------

def test_valid_pdf_is_accepted_as_office_document():
    validate_office_document_upload(_file("contrato.pdf", VALID_PDF, "application/pdf"))


def test_office_document_rejects_image_with_wrong_signature():
    bad = _file("contrato.docx", b"not-docx-zip", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    with pytest.raises(drf_serializers.ValidationError):
        validate_office_document_upload(bad)


# ---------------------------------------------------------------------------
# Logo: stricter size cap + SVG-allowed
# ---------------------------------------------------------------------------

def test_logo_oversize_cap_is_5mb():
    payload = VALID_PNG + b"x" * (6 * 1024 * 1024)  # 6 MB > 5 MB logo cap
    with pytest.raises(drf_serializers.ValidationError) as exc:
        validate_logo_upload(_file("big.png", payload, "image/png"))
    assert "5 mb" in str(exc.value).lower()


def test_logo_renames_to_uuid():
    upload = _file("user-supplied-filename.png", VALID_PNG, "image/png")
    validate_logo_upload(upload)
    # Filename should now be a 32-hex UUID followed by .png — never the original.
    assert upload.name != "user-supplied-filename.png"
    assert upload.name.endswith(".png")


# ---------------------------------------------------------------------------
# Multi-file upload semantics
# ---------------------------------------------------------------------------

def test_multiple_uploads_all_valid_pass():
    files = [
        _file("a.pdf", VALID_PDF, "application/pdf"),
        _file("b.jpg", VALID_JPEG, "image/jpeg"),
        _file("c.png", VALID_PNG, "image/png"),
    ]
    out = validate_multiple_uploads(files, DOCUMENT_KIND)
    assert len(out) == 3


def test_multiple_uploads_one_invalid_rejects_batch():
    files = [
        _file("a.pdf", VALID_PDF, "application/pdf"),
        _file("evil.pdf", b"MZ\x90 fake", "application/pdf"),  # bad
        _file("c.png", VALID_PNG, "image/png"),
    ]
    with pytest.raises(drf_serializers.ValidationError) as exc:
        validate_multiple_uploads(files, DOCUMENT_KIND)
    # The exception should identify which file index failed.
    assert "file_2" in str(exc.value)


def test_multiple_uploads_empty_list_is_rejected():
    with pytest.raises(drf_serializers.ValidationError):
        validate_multiple_uploads([], DOCUMENT_KIND)


# ---------------------------------------------------------------------------
# Kind specs sanity — guards against accidental allow-list drift.
# ---------------------------------------------------------------------------

def test_document_kind_does_not_allow_executable_suffix():
    assert ".exe" not in DOCUMENT_KIND.suffixes
    assert ".sh" not in DOCUMENT_KIND.suffixes
    assert ".js" not in DOCUMENT_KIND.suffixes


def test_image_kind_does_not_allow_office_documents():
    assert ".docx" not in IMAGE_KIND.suffixes
    assert ".pdf" not in IMAGE_KIND.suffixes


def test_logo_kind_caps_at_5mb():
    assert LOGO_KIND.max_size == 5 * 1024 * 1024


def test_office_kind_allows_docx():
    assert ".docx" in OFFICE_DOCUMENT_KIND.suffixes
    assert ".doc" in OFFICE_DOCUMENT_KIND.suffixes


# ---------------------------------------------------------------------------
# Public façade — exercise validate_upload directly to lock the contract.
# ---------------------------------------------------------------------------

def test_validate_upload_returns_file_on_success():
    upload = _file("ok.pdf", VALID_PDF, "application/pdf")
    out = validate_upload(upload, DOCUMENT_KIND)
    assert out is upload


def test_validate_upload_rejects_none():
    with pytest.raises(drf_serializers.ValidationError):
        validate_upload(None, DOCUMENT_KIND)
