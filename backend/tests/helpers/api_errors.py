def get_error(resp):
    data = resp.data
    assert "error" in data, f"Expected error payload, got: {data}"
    return data["error"]


def get_error_detail(resp) -> str:
    return get_error(resp).get("detail", "")


def get_error_fields(resp) -> dict:
    return get_error(resp).get("fields", {}) or {}


def assert_field_error(resp, field) -> list[str]:
    fields = get_error_fields(resp)
    assert field in fields, f"Expected field '{field}' in error fields: {fields}"
    values = fields[field]
    if not isinstance(values, list):
        values = [values]
    return values
