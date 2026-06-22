from django.test import override_settings

from core import settings as core_settings


def test_prod_settings_check_allows_debug_true():
    with override_settings(
        DEBUG=True,
        SECRET_KEY=None,
        FRONTEND_BASE_URL=None,
        GOOGLE_CLIENT_ID=None,
        EMAIL_BACKEND="django.core.mail.backends.console.EmailBackend",
        EMAIL_HOST=None,
        EMAIL_HOST_USER=None,
        EMAIL_HOST_PASSWORD=None,
        DEFAULT_FROM_EMAIL=None,
    ):
        errors = core_settings.prod_settings_check(app_configs=None)
    assert errors == []


def test_prod_settings_check_fails_debug_false_missing_required():
    with override_settings(
        DEBUG=False,
        SECRET_KEY=None,
        FRONTEND_BASE_URL="",
        GOOGLE_CLIENT_ID=None,
        EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend",
        EMAIL_HOST=None,
        EMAIL_HOST_USER=None,
        EMAIL_HOST_PASSWORD=None,
        DEFAULT_FROM_EMAIL=None,
    ):
        errors = core_settings.prod_settings_check(app_configs=None)
    error_ids = {error.id for error in errors}
    # E003 (GOOGLE_CLIENT_ID) is only raised when Google login is enabled
    # — this minimal config disables it, so it should not appear.
    assert {"core.E001", "core.E002", "core.E004"} <= error_ids
    assert "core.E003" not in error_ids
