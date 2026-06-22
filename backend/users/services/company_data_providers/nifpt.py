import requests
from django.conf import settings

from .base import (
    CompanyDataProviderDisabled,
    CompanyDataProviderInvalidResponse,
    CompanyDataProviderNotFound,
    CompanyDataProviderUnavailable,
)


class NifPtCompanyDataProvider:
    name = "nifpt"

    def lookup(self, nif: str) -> dict:
        if not getattr(settings, "NIFPT_LOOKUP_ENABLED", False):
            raise CompanyDataProviderDisabled("provider_disabled")
        api_key = getattr(settings, "NIFPT_API_KEY", "")
        if not api_key:
            raise CompanyDataProviderDisabled("provider_disabled")
        base_url = getattr(settings, "NIFPT_API_URL", "https://www.nif.pt/").strip() or "https://www.nif.pt/"

        try:
            response = requests.get(
                base_url,
                params={"json": 1, "q": nif, "key": api_key},
                timeout=3,
            )
        except requests.RequestException as exc:
            raise CompanyDataProviderUnavailable("provider_unavailable") from exc

        if response.status_code == 404:
            raise CompanyDataProviderNotFound("company_not_found")
        if response.status_code >= 500:
            raise CompanyDataProviderUnavailable("provider_unavailable")
        if response.status_code != 200:
            raise CompanyDataProviderInvalidResponse("provider_invalid_response")

        payload = response.json()
        if not isinstance(payload, dict):
            raise CompanyDataProviderInvalidResponse("provider_invalid_response")
        if payload.get("result") != "success":
            raise CompanyDataProviderNotFound("company_not_found")
        records = payload.get("records")
        if not isinstance(records, dict):
            raise CompanyDataProviderInvalidResponse("provider_invalid_response")
        record = records.get(str(nif))
        if not isinstance(record, dict):
            raise CompanyDataProviderNotFound("company_not_found")

        pc4 = str(record.get("pc4") or "").strip()
        pc3 = str(record.get("pc3") or "").strip()
        postal_code = f"{pc4}-{pc3}" if pc4 and pc3 else pc4 or pc3

        legal_name = str(record.get("title") or "").strip()
        if not legal_name:
            raise CompanyDataProviderInvalidResponse("provider_invalid_response")

        return {
            "nif": str(record.get("nif") or nif),
            "legal_name": legal_name,
            "trade_name": "",
            "status": str(record.get("status") or "unknown").strip().lower() or "unknown",
            "address_line": str(record.get("address") or "").strip(),
            "postal_code": postal_code,
            "city": str(record.get("city") or "").strip(),
            "country": "PT",
        }
