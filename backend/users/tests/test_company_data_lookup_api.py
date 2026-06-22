from unittest.mock import patch
from datetime import timedelta

import pytest
from django.test import override_settings
from django.core.cache import cache
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from users.models import Invitation, User, CompanyProfile
from users.services.company_data_lookup import (
    CompanyDataLookupResult,
    CompanyDataProviderUnavailable,
)
from users.services.company_data_providers.base import CompanyDataProviderDisabled
from users.services.company_data_providers.nifpt import NifPtCompanyDataProvider


@pytest.fixture(autouse=True)
def clear_lookup_cache():
    cache.clear()


@pytest.mark.django_db
@patch("users.auth_views.lookup_company_data")
def test_company_data_lookup_returns_normalized_payload(mock_lookup):
    mock_lookup.return_value = CompanyDataLookupResult(
        success=True,
        source="external_lookup",
        provider="nifpt",
        provider_status="ok",
        fetched_at="2026-03-13T11:00:00Z",
        data={
            "nif": "501964843",
            "legal_name": "Empresa Exemplo, Lda",
            "trade_name": "",
            "status": "active",
            "address_line": "Rua Exemplo 10",
            "postal_code": "1000-100",
            "city": "Lisboa",
            "country": "PT",
        },
        warnings=[],
    )
    client = APIClient()

    resp = client.post("/api/company-data/lookup/", {"nif": "501964843"}, format="json")

    assert resp.status_code == status.HTTP_200_OK
    payload = resp.data["lookup"]
    assert payload["provider"] == "nifpt"
    assert payload["data"]["legal_name"] == "Empresa Exemplo, Lda"
    assert payload["data"]["city"] == "Lisboa"


@pytest.mark.django_db
@patch("users.auth_views.lookup_company_data")
def test_company_data_lookup_uses_cache_per_nif(mock_lookup):
    mock_lookup.return_value = CompanyDataLookupResult(
        success=True,
        source="external_lookup",
        provider="nifpt",
        provider_status="ok",
        fetched_at="2026-03-13T11:00:00Z",
        data={
            "nif": "501964843",
            "legal_name": "Empresa Cache",
            "trade_name": "",
            "status": "active",
            "address_line": "",
            "postal_code": "",
            "city": "Lisboa",
            "country": "PT",
        },
        warnings=[],
    )
    client = APIClient()

    first = client.post("/api/company-data/lookup/", {"nif": "501964843"}, format="json")
    second = client.post("/api/company-data/lookup/", {"nif": "501964843"}, format="json")

    assert first.status_code == status.HTTP_200_OK
    assert second.status_code == status.HTTP_200_OK
    assert mock_lookup.call_count == 1


@pytest.mark.django_db
def test_company_data_lookup_rejects_invalid_nif():
    client = APIClient()

    resp = client.post("/api/company-data/lookup/", {"nif": "123"}, format="json")

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert resp.data["code"] == "invalid_nif"


@pytest.mark.django_db
@override_settings(NIFPT_LOOKUP_ENABLED=False, NIFPT_API_KEY="")
def test_company_data_lookup_disabled_returns_503():
    client = APIClient()

    resp = client.post("/api/company-data/lookup/", {"nif": "501964843"}, format="json")

    assert resp.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
    assert resp.data["code"] == "provider_unavailable"


@pytest.mark.django_db
@patch("users.auth_views.lookup_company_data", side_effect=CompanyDataProviderUnavailable("provider_unavailable"))
def test_company_data_lookup_provider_unavailable_returns_503(_mock_lookup):
    client = APIClient()

    resp = client.post("/api/company-data/lookup/", {"nif": "501964843"}, format="json")

    assert resp.status_code == status.HTTP_503_SERVICE_UNAVAILABLE


@override_settings(NIFPT_LOOKUP_ENABLED=False, NIFPT_API_KEY="")
def test_nifpt_provider_respects_feature_flag():
    provider = NifPtCompanyDataProvider()

    with pytest.raises(CompanyDataProviderDisabled):
        provider.lookup("501964843")


@override_settings(NIFPT_LOOKUP_ENABLED=True, NIFPT_API_KEY="test-key", NIFPT_API_URL="https://www.nif.pt/")
@patch("users.services.company_data_providers.nifpt.requests.get")
def test_nifpt_provider_parses_real_response_shape(mock_get):
    mock_get.return_value.status_code = 200
    mock_get.return_value.json.return_value = {
        "result": "success",
        "records": {
            "509442013": {
                "nif": 509442013,
                "title": "Nexperience Lda",
                "address": "Rua da Lionesa Nº 446, Edifício G20",
                "pc4": "4465",
                "pc3": "671",
                "city": "Leça do Balio",
                "status": "active",
            }
        },
    }

    payload = NifPtCompanyDataProvider().lookup("509442013")

    assert payload == {
        "nif": "509442013",
        "legal_name": "Nexperience Lda",
        "trade_name": "",
        "status": "active",
        "address_line": "Rua da Lionesa Nº 446, Edifício G20",
        "postal_code": "4465-671",
        "city": "Leça do Balio",
        "country": "PT",
    }
    mock_get.assert_called_once()


@pytest.mark.django_db
def test_company_registration_persists_lookup_metadata():
    client = APIClient()
    payload = {
        "email": "lookup-register@example.com",
        "password1": "StrongPass123!",
        "password2": "StrongPass123!",
        "nif": "123456789",
        "legal_name": "Empresa Lookup",
        "address_line": "Rua Exemplo 10",
        "postal_code": "1000-100",
        "city": "Lisboa",
        "company_email": "lookup-register@example.com",
        "contact_name": "Ana Silva",
        "contact_email": "ana.silva@empresa.com",
        "data_origin": {
            "legal_name": "external_lookup",
            "address_line": "external_lookup",
            "postal_code": "external_lookup",
            "city": "external_lookup",
        },
        "lookup_meta": {
            "provider": "nifpt",
            "fetched_at": "2026-03-13T11:00:00Z",
        },
    }

    resp = client.post("/api/companies/register/", payload, format="json")

    assert resp.status_code == status.HTTP_201_CREATED
    user = User.objects.get(email="lookup-register@example.com")
    profile = CompanyProfile.objects.get(user=user)
    assert profile.tipo_validacao == "automatic"
    assert profile.data_origin["legal_name"] == "external_lookup"
    assert profile.lookup_meta["provider"] == "nifpt"


@pytest.mark.django_db
def test_company_invite_signup_persists_lookup_metadata():
    invitation = Invitation.objects.create(
        email="lookup-invite@example.com",
        role="company",
        target_role="company",
        expires_at=timezone.now() + timedelta(days=1),
    )
    client = APIClient()
    payload = {
        "invitation_token": str(invitation.token),
        "nif": "123456789",
        "company_name": "Empresa Convite",
        "password1": "StrongPass123!",
        "password2": "StrongPass123!",
        "legal_name": "Empresa Convite",
        "address_line": "Rua Convite 10",
        "postal_code": "2000-200",
        "city": "Santarém",
        "company_email": "lookup-invite@example.com",
        "contact_name": "Ana Silva",
        "contact_email": "ana.silva@empresa.com",
        "data_origin": {
            "legal_name": "external_lookup",
            "address_line": "external_lookup",
            "postal_code": "external_lookup",
            "city": "external_lookup",
        },
        "lookup_meta": {
            "provider": "nifpt",
            "fetched_at": "2026-03-13T11:00:00Z",
        },
    }

    resp = client.post("/api/companies/invite-signup/", payload, format="json")

    assert resp.status_code == status.HTTP_201_CREATED
    user = User.objects.get(email="lookup-invite@example.com")
    profile = CompanyProfile.objects.get(user=user)
    assert profile.tipo_validacao == "automatic"
    assert profile.address_line == "Rua Convite 10"
    assert profile.data_origin["city"] == "external_lookup"
    assert profile.lookup_meta["provider"] == "nifpt"
