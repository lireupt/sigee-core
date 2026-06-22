from django.conf import settings
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler


def _build_error_payload(code: str, detail: str, fields=None):
    payload = {"error": {"code": code, "detail": detail}}
    if fields:
        payload["error"]["fields"] = fields
    return payload


def _stringify_detail(detail):
    if isinstance(detail, list) and detail:
        return str(detail[0])
    if isinstance(detail, dict):
        return "Invalid input."
    if detail is None:
        return ""
    return str(detail)


def _normalize_fields(data):
    if not isinstance(data, dict):
        return {}
    fields = {}
    for key, value in data.items():
        if key == "detail":
            continue
        if isinstance(value, list):
            fields[key] = [str(item) for item in value]
        elif isinstance(value, dict):
            fields[key] = value
        else:
            fields[key] = [str(value)]
    return fields


def api_exception_handler(exc, context):
    response = drf_exception_handler(exc, context)
    if response is not None:
        code = getattr(exc, "default_code", "error")
        detail = None
        fields = {}
        data = response.data

        if isinstance(data, dict):
            if "detail" in data:
                detail = data.get("detail")
                fields = _normalize_fields(data)
            else:
                fields = _normalize_fields(data)
        elif isinstance(data, list):
            fields = {"non_field_errors": [str(item) for item in data]}
        else:
            detail = data

        if detail is None and isinstance(fields, dict) and fields.get("non_field_errors"):
            non_field = fields.get("non_field_errors") or []
            if isinstance(non_field, list) and non_field:
                detail = str(non_field[0])

        if detail is None:
            detail = "Invalid input." if code == "invalid" else "Request failed."

        detail = _stringify_detail(detail)

        if fields and not isinstance(fields, dict):
            fields = {"non_field_errors": [str(fields)]}
        if "non_field_errors" in fields and isinstance(fields["non_field_errors"], list):
            fields["non_field_errors"] = [str(item) for item in fields["non_field_errors"]]

        response.data = _build_error_payload(code, detail, fields)
        return response

    if settings.DEBUG:
        detail = str(exc)
    else:
        detail = "Unexpected error."

    return Response(
        _build_error_payload("server_error", detail),
        status=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )
