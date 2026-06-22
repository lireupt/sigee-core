import pytest
from rest_framework.exceptions import ValidationError, PermissionDenied, NotAuthenticated, NotFound
from rest_framework.test import APIRequestFactory

from core.utils.exception_handler import api_exception_handler
from tests.helpers.api_errors import get_error, get_error_detail, get_error_fields


@pytest.fixture
def api_request():
    return APIRequestFactory().get("/any/")


def _assert_error_schema(resp):
    assert resp is not None
    error = get_error(resp)
    assert "code" in error
    assert "detail" in error


def test_exception_handler_validation_error(api_request):
    exc = ValidationError({"email": ["Invalid email."]})
    resp = api_exception_handler(exc, {"request": api_request, "view": None})
    _assert_error_schema(resp)
    fields = get_error_fields(resp)
    assert fields["email"]


def test_exception_handler_permission_denied(api_request):
    exc = PermissionDenied("Nope")
    resp = api_exception_handler(exc, {"request": api_request, "view": None})
    _assert_error_schema(resp)


def test_exception_handler_not_authenticated(api_request):
    exc = NotAuthenticated()
    resp = api_exception_handler(exc, {"request": api_request, "view": None})
    _assert_error_schema(resp)


def test_exception_handler_not_found(api_request):
    exc = NotFound("Missing")
    resp = api_exception_handler(exc, {"request": api_request, "view": None})
    _assert_error_schema(resp)


def test_exception_handler_generic_exception_hides_details_in_production(api_request, settings):
    settings.DEBUG = False
    exc = Exception("boom")
    resp = api_exception_handler(exc, {"request": api_request, "view": None})
    _assert_error_schema(resp)
    assert get_error_detail(resp) == "Unexpected error."


def test_exception_handler_validation_error_string(api_request):
    exc = ValidationError("Mensagem clara.")
    resp = api_exception_handler(exc, {"request": api_request, "view": None})
    _assert_error_schema(resp)
    assert get_error_detail(resp) == "Mensagem clara."


def test_exception_handler_validation_error_list(api_request):
    exc = ValidationError(["Erro A", "Erro B"])
    resp = api_exception_handler(exc, {"request": api_request, "view": None})
    _assert_error_schema(resp)
    assert get_error_detail(resp) == "Erro A"
    fields = get_error_fields(resp)
    assert fields.get("non_field_errors") == ["Erro A", "Erro B"]
