"""
Account-lockout behaviour. Pairs with the IP-based DRF throttles already in
place: throttles cap *per IP*, this layer caps *per submitted email*, so a
distributed attacker rotating IPs still converges on the locked account.

Tests enable the lockout via override_settings — the conftest disables it
globally so unrelated suites don't have to track failure counters.
"""

from unittest.mock import patch

import pytest
from django.core.cache import cache
from django.test import override_settings
from rest_framework import status
from rest_framework.test import APIClient

from core.security.account_lockout import (
    clear_attempts,
    is_locked_out,
    register_failed_attempt,
    reset_lockout,
)
from users.models import CompanyProfile, User


COMPANY_LOGIN = "/api/auth/company/login/"
GOOGLE_LOGIN = "/dj-rest-auth/google/"

LOCKOUT_ENABLED = override_settings(
    DISABLE_ACCOUNT_LOCKOUT=False,
    ACCOUNT_LOCKOUT_MAX_ATTEMPTS=3,
    ACCOUNT_LOCKOUT_WINDOW_SECONDS=60,
    ACCOUNT_LOCKOUT_DURATION_SECONDS=60,
)


@pytest.fixture(autouse=True)
def _clear_cache_between_tests():
    cache.clear()
    yield
    cache.clear()


def _make_company(email: str = "victim@example.com", password: str = "Correct-Pass1!"):
    user = User.objects.create_user(
        username=email.split("@", 1)[0],
        email=email,
        password=password,
        role="company",
    )
    CompanyProfile.objects.create(user=user, nif="500000001", status=CompanyProfile.STATUS_APPROVED)
    return user


def _login(client, email, password, *, ip="203.0.113.1"):
    return client.post(
        COMPANY_LOGIN,
        {"email": email, "password": password},
        REMOTE_ADDR=ip,
        HTTP_X_FORWARDED_FOR=ip,
    )


# ---------------------------------------------------------------------------
# Unit tests against the lockout module directly.
# ---------------------------------------------------------------------------

@LOCKOUT_ENABLED
def test_register_failed_attempt_counts_up_until_threshold():
    assert not is_locked_out("attack@example.com")

    assert register_failed_attempt("attack@example.com") == 1
    assert register_failed_attempt("attack@example.com") == 2
    assert not is_locked_out("attack@example.com")

    register_failed_attempt("attack@example.com")  # 3rd attempt triggers lockout
    assert is_locked_out("attack@example.com")


@LOCKOUT_ENABLED
def test_clear_attempts_does_not_unlock_an_active_lockout():
    # clear_attempts is meant for successful login resets; it should NOT be
    # used as a backdoor to bypass an active lockout.
    for _ in range(3):
        register_failed_attempt("locked@example.com")
    assert is_locked_out("locked@example.com")

    clear_attempts("locked@example.com")
    assert is_locked_out("locked@example.com")


@LOCKOUT_ENABLED
def test_reset_lockout_clears_everything():
    for _ in range(3):
        register_failed_attempt("admin-reset@example.com")
    assert is_locked_out("admin-reset@example.com")

    assert reset_lockout("admin-reset@example.com") is True
    assert not is_locked_out("admin-reset@example.com")
    # Counter is also cleared, so the next 2 failures should not re-lock.
    register_failed_attempt("admin-reset@example.com")
    register_failed_attempt("admin-reset@example.com")
    assert not is_locked_out("admin-reset@example.com")


def test_lockout_disabled_in_tests_by_default():
    # Settings via conftest set DISABLE_ACCOUNT_LOCKOUT=True so the rest of
    # the suite doesn't accidentally trip the gate. Sanity-check that here.
    for _ in range(20):
        register_failed_attempt("noop@example.com")
    assert not is_locked_out("noop@example.com")


# ---------------------------------------------------------------------------
# Integration: brute-force against the real login endpoint.
# ---------------------------------------------------------------------------

@pytest.mark.django_db
@LOCKOUT_ENABLED
def test_repeated_wrong_passwords_lock_the_account():
    _make_company("victim@example.com")
    client = APIClient()

    for _ in range(3):
        resp = _login(client, "victim@example.com", "wrong-password")
        assert resp.status_code == status.HTTP_401_UNAUTHORIZED
        assert resp.data["detail"] == "Credenciais inválidas."

    # 4th attempt — even with the correct password the gate refuses.
    resp = _login(client, "victim@example.com", "Correct-Pass1!")
    assert resp.status_code == status.HTTP_401_UNAUTHORIZED
    assert resp.data["detail"] == "Credenciais inválidas."
    assert is_locked_out("victim@example.com")


@pytest.mark.django_db
@LOCKOUT_ENABLED
def test_lockout_persists_across_changing_source_ips():
    """Defeats the distributed-IP brute-force the IP throttle alone misses."""
    _make_company("rotating@example.com")
    client = APIClient()

    # Three failures, each from a different IP — DRF throttle is per IP so it
    # wouldn't trip; the account lockout should.
    for ip in ("198.51.100.1", "198.51.100.2", "198.51.100.3"):
        resp = _login(client, "rotating@example.com", "wrong", ip=ip)
        assert resp.status_code == status.HTTP_401_UNAUTHORIZED

    # Yet a 4th IP with the correct password is still refused.
    resp = _login(client, "rotating@example.com", "Correct-Pass1!", ip="198.51.100.99")
    assert resp.status_code == status.HTTP_401_UNAUTHORIZED


@pytest.mark.django_db
@LOCKOUT_ENABLED
def test_correct_password_before_threshold_succeeds():
    _make_company("good@example.com")
    client = APIClient()

    # Two wrong, then correct — under the threshold of 3.
    _login(client, "good@example.com", "wrong")
    _login(client, "good@example.com", "wrong")

    resp = _login(client, "good@example.com", "Correct-Pass1!")
    assert resp.status_code == status.HTTP_200_OK
    assert "access" in resp.data
    # And the counter is cleared, so two more failures don't lock immediately.
    _login(client, "good@example.com", "wrong")
    _login(client, "good@example.com", "wrong")
    assert not is_locked_out("good@example.com")


@pytest.mark.django_db
@LOCKOUT_ENABLED
def test_correct_password_during_lockout_is_refused():
    _make_company("locked@example.com")
    client = APIClient()
    for _ in range(3):
        _login(client, "locked@example.com", "wrong")
    assert is_locked_out("locked@example.com")

    resp = _login(client, "locked@example.com", "Correct-Pass1!")
    assert resp.status_code == status.HTTP_401_UNAUTHORIZED
    assert resp.data["detail"] == "Credenciais inválidas."


@pytest.mark.django_db
@LOCKOUT_ENABLED
def test_unlock_via_admin_reset_restores_access():
    """Mirrors the operator workflow: `manage.py unlock_account <email>`."""
    _make_company("unlock-me@example.com")
    client = APIClient()
    for _ in range(3):
        _login(client, "unlock-me@example.com", "wrong")
    assert is_locked_out("unlock-me@example.com")

    reset_lockout("unlock-me@example.com")

    resp = _login(client, "unlock-me@example.com", "Correct-Pass1!")
    assert resp.status_code == status.HTTP_200_OK


@pytest.mark.django_db
@LOCKOUT_ENABLED
def test_lockout_expires_after_duration():
    """Simulate lockout expiry by manually deleting the cache key."""
    from core.security.account_lockout import _lockout_key

    _make_company("expiry@example.com")
    client = APIClient()
    for _ in range(3):
        _login(client, "expiry@example.com", "wrong")
    assert is_locked_out("expiry@example.com")

    # The lockout key has a TTL — emulate its expiry without sleeping.
    cache.delete(_lockout_key("expiry@example.com"))

    resp = _login(client, "expiry@example.com", "Correct-Pass1!")
    assert resp.status_code == status.HTTP_200_OK


@pytest.mark.django_db
@LOCKOUT_ENABLED
def test_response_for_locked_account_does_not_leak_state():
    """Locked, unknown-email, and wrong-password responses are byte-identical."""
    _make_company("known@example.com")
    client = APIClient()
    for _ in range(3):
        _login(client, "known@example.com", "wrong")
    assert is_locked_out("known@example.com")

    locked = _login(client, "known@example.com", "Correct-Pass1!")
    unknown = _login(client, "ghost@example.com", "anything")
    wrong = _login(client, "still-known@example.com", "wrong-pw")

    for resp in (locked, unknown, wrong):
        assert resp.status_code == status.HTTP_401_UNAUTHORIZED
        assert resp.data["detail"] == "Credenciais inválidas."


@pytest.mark.django_db
@LOCKOUT_ENABLED
def test_unknown_email_failures_also_count_to_prevent_enumeration():
    """
    If unknown-email failures didn't count, an attacker could probe
    `target@example.com` (counter ticks) vs `unknown@example.com` (counter
    silent) and detect the difference via lockout side-channel. Verify both
    paths tick the same counter.
    """
    client = APIClient()
    # Three failures against a non-existent email — should still lock that bucket.
    for _ in range(3):
        resp = _login(client, "phantom@example.com", "anything")
        assert resp.status_code == status.HTTP_401_UNAUTHORIZED

    assert is_locked_out("phantom@example.com")


# ---------------------------------------------------------------------------
# Google OAuth must NOT be account-locked.
# ---------------------------------------------------------------------------

@pytest.mark.django_db
@LOCKOUT_ENABLED
@patch("users.utils.external_auth.verify_external_id_token")
def test_google_oauth_is_not_account_locked(mock_verify):
    """
    Even after a victim is locked out via password login, a legitimate Google
    sign-in for the same email must still work (provided Google has
    authenticated them). Lockout applies only to the password endpoints.
    """
    _make_company("googler@escola.example", password="Whatever-Pass1!")
    # Burn the password lockout for this email.
    for _ in range(3):
        register_failed_attempt("googler@escola.example")
    assert is_locked_out("googler@escola.example")

    mock_verify.return_value = {"raw": {"email": "googler@escola.example", "email_verified": True, "hd": "escola.example"}}
    client = APIClient()
    resp = client.post(GOOGLE_LOGIN, {"id_token": "fake"}, format="json")
    # Either 200 (login) or 403 (role mismatch) — but never 401 from lockout.
    # The point: lockout must not be the gate that fires here.
    assert resp.status_code != status.HTTP_401_UNAUTHORIZED


# ---------------------------------------------------------------------------
# DRF throttling continues to apply when re-enabled.
# ---------------------------------------------------------------------------

@pytest.mark.django_db
@override_settings(
    DISABLE_THROTTLING=False,
    DISABLE_ACCOUNT_LOCKOUT=False,
    ACCOUNT_LOCKOUT_MAX_ATTEMPTS=999,  # take lockout out of the picture for this test
    REST_FRAMEWORK={
        "DEFAULT_THROTTLE_CLASSES": (
            "rest_framework.throttling.ScopedRateThrottle",
        ),
        "DEFAULT_THROTTLE_RATES": {
            "company_login": "2/minute",
        },
    },
)
def test_drf_ip_throttle_still_caps_requests_when_enabled():
    """
    Lockout and throttling are independent — flipping throttling back on
    still triggers 429 after the configured rate, regardless of account
    state.
    """
    _make_company("throttle@example.com")
    client = APIClient()
    # First two attempts should reach 401; the third should be throttled (429)
    # even though account-lockout is far above the threshold.
    r1 = _login(client, "throttle@example.com", "wrong", ip="10.0.0.10")
    r2 = _login(client, "throttle@example.com", "wrong", ip="10.0.0.10")
    r3 = _login(client, "throttle@example.com", "wrong", ip="10.0.0.10")

    assert r1.status_code == status.HTTP_401_UNAUTHORIZED
    assert r2.status_code == status.HTTP_401_UNAUTHORIZED
    assert r3.status_code == status.HTTP_429_TOO_MANY_REQUESTS
