from django.test import override_settings

from core.utils.frontend_urls import frontend_join, invite_company_url


@override_settings(FRONTEND_BASE_URL="http://localhost:5173")
def test_frontend_join_normalizes_slashes():
    assert frontend_join("invite/abc") == "http://localhost:5173/invite/abc"
    assert frontend_join("/invite/abc") == "http://localhost:5173/invite/abc"


@override_settings(FRONTEND_BASE_URL="http://localhost:5173/")
def test_frontend_join_trailing_slash_is_ignored():
    assert frontend_join("/invite/abc") == "http://localhost:5173/invite/abc"


@override_settings(FRONTEND_BASE_URL="http://localhost:5173")
def test_invite_company_url_uses_base_url():
    assert invite_company_url("tok123") == "http://localhost:5173/company/invite/tok123"
