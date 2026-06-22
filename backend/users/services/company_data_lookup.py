from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone

from users.services.company_data_providers import NifPtCompanyDataProvider
from users.services.company_data_providers.base import (
    CompanyDataProviderDisabled,
    CompanyDataProviderInvalidResponse,
    CompanyDataProviderNotFound,
    CompanyDataProviderUnavailable,
)
from users.utils.nif_validation import normalize_portuguese_nif, validate_portuguese_nif


@dataclass
class CompanyDataLookupResult:
    success: bool
    source: str
    provider: str
    provider_status: str
    fetched_at: str | None
    data: dict
    warnings: list[str]

    def to_dict(self) -> dict:
        return asdict(self)


LOOKUP_ORIGIN_EXTERNAL = "external_lookup"
LOOKUP_ORIGIN_MANUAL = "manual"
LOOKUP_FIELDS = ("legal_name", "trade_name", "address_line", "postal_code", "city")


def _first_present(raw: dict, *keys: str) -> str:
    for key in keys:
        value = raw.get(key)
        if value is not None:
            text = str(value).strip()
            if text:
                return text
    return ""


def _normalize_status(raw: dict) -> str:
    value = _first_present(raw, "status", "state", "situation").lower()
    if value in {"active", "ativa", "ativo"}:
        return "active"
    if value in {"inactive", "inativa", "inativo"}:
        return "inactive"
    if value in {"dissolved", "dissolvida"}:
        return "dissolved"
    return "unknown"


def normalize_company_lookup_payload(nif: str, provider: str, raw: dict) -> CompanyDataLookupResult:
    # Providers may return richer payloads internally; the service contracts them
    # into the stable onboarding shape consumed by the API and UI.
    normalized = CompanyDataLookupResult(
        success=True,
        source=LOOKUP_ORIGIN_EXTERNAL,
        provider=provider,
        provider_status="ok",
        fetched_at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        data={
            "nif": nif,
            "legal_name": _first_present(raw, "legal_name", "name", "nome"),
            "trade_name": _first_present(raw, "trade_name", "commercial_name", "nome_comercial"),
            "status": _first_present(raw, "status") or _normalize_status(raw),
            "address_line": _first_present(raw, "address_line", "address", "morada"),
            "postal_code": _first_present(raw, "postal_code", "zip_code", "codigo_postal"),
            "city": _first_present(raw, "city", "locality", "cidade"),
            "country": _first_present(raw, "country") or "PT",
        },
        warnings=[],
    )
    if not normalized.data["legal_name"]:
        normalized.warnings.append("Nome legal não disponível no fornecedor externo.")
    return normalized


def lookup_company_data(nif: str) -> CompanyDataLookupResult:
    normalized_nif = normalize_portuguese_nif(nif)
    validate_portuguese_nif(normalized_nif)
    provider = NifPtCompanyDataProvider()
    raw = provider.lookup(normalized_nif)
    return normalize_company_lookup_payload(normalized_nif, provider.name, raw)


def sanitize_company_data_origin(payload: dict | None) -> dict:
    cleaned = {}
    for field, origin in (payload or {}).items():
        if field not in LOOKUP_FIELDS:
            continue
        if origin in {LOOKUP_ORIGIN_EXTERNAL, LOOKUP_ORIGIN_MANUAL}:
            cleaned[field] = origin
    return cleaned


def build_company_lookup_meta(payload: dict | None) -> dict:
    payload = payload or {}
    provider = str(payload.get("provider") or "").strip()
    fetched_at = str(payload.get("fetched_at") or "").strip()
    if not provider and not fetched_at:
        return {}
    meta = {}
    if provider:
        meta["provider"] = provider
    if fetched_at:
        meta["fetched_at"] = fetched_at
    return meta


__all__ = [
    "CompanyDataLookupResult",
    "CompanyDataProviderNotFound",
    "CompanyDataProviderUnavailable",
    "CompanyDataProviderInvalidResponse",
    "CompanyDataProviderDisabled",
    "LOOKUP_FIELDS",
    "LOOKUP_ORIGIN_EXTERNAL",
    "LOOKUP_ORIGIN_MANUAL",
    "build_company_lookup_meta",
    "lookup_company_data",
    "sanitize_company_data_origin",
]
