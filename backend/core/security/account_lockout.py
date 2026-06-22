"""
Per-account brute-force lockout for SIGEE.

DRF throttling already caps requests per IP, but a distributed attacker with
many source IPs can grind through that gate and still pound a single account.
This module adds a second layer that counts failed password attempts by the
*submitted email* — not by IP — so an attack converges on the account regardless
of how many IPs it rotates through.

Identifier: the email submitted at the login form (lowercased). We deliberately
key on the submitted email, not on user_id:
  - If the email matches a real user, the real user gets locked.
  - If the email doesn't match any user, the attacker locks *themselves* out
    on that bucket — both responses are indistinguishable, so the side-channel
    that would otherwise let an attacker enumerate accounts is closed.

Trade-off: this creates a self-DoS vector — a third party who knows a victim's
email can lock them out for `ACCOUNT_LOCKOUT_DURATION_SECONDS`. We accept this
because (a) the IP throttle already absorbs single-attacker DoS, (b) the cap
recovers automatically after the window, and (c) an admin can clear lockouts
via `python manage.py unlock_account <email>`. This is the same trade-off
django-axes and most account-lockout systems make.
"""

from __future__ import annotations

import hashlib
import logging

from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)


DEFAULT_MAX_ATTEMPTS = 5
DEFAULT_WINDOW_SECONDS = 15 * 60  # rolling failure window
DEFAULT_LOCKOUT_SECONDS = 15 * 60  # how long the lockout sticks


def _setting(name: str, default):
    return getattr(settings, name, default)


def _enabled() -> bool:
    # Mirror the throttling toggle used by tests/conftest. Tests opt-in to
    # lockout behaviour via override_settings(DISABLE_ACCOUNT_LOCKOUT=False).
    return not getattr(settings, "DISABLE_ACCOUNT_LOCKOUT", False)


def _normalize(email: str) -> str:
    return (email or "").strip().lower()


def _identifier(email: str) -> str:
    """
    Cache key built from the email. We hash it so the cache backend doesn't
    leak emails through key inspection (Redis MONITOR, dump tools, etc.) and
    so unusual characters can't break the key encoding.
    """
    normalized = _normalize(email)
    if not normalized:
        return "no-email"
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:32]
    return digest


def _attempts_key(email: str) -> str:
    return f"sigee:account_lockout:attempts:{_identifier(email)}"


def _lockout_key(email: str) -> str:
    return f"sigee:account_lockout:lockout:{_identifier(email)}"


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def is_locked_out(email: str) -> bool:
    """Return True if `email` is currently locked. Empty email is never locked."""
    if not _enabled() or not _normalize(email):
        return False
    return cache.get(_lockout_key(email)) is not None


def lockout_remaining_seconds(email: str) -> int:
    """
    Best-effort remaining lockout time in seconds. Returns 0 if not locked
    or if the cache backend doesn't expose TTL information.
    """
    if not is_locked_out(email):
        return 0
    # django's cache API doesn't expose TTL portably across backends, so
    # we fall back to the configured default. Good enough for messaging;
    # not authoritative for security decisions.
    return int(_setting("ACCOUNT_LOCKOUT_DURATION_SECONDS", DEFAULT_LOCKOUT_SECONDS))


def register_failed_attempt(email: str, *, request=None) -> int:
    """
    Record a failed login attempt for `email`. Returns the new failure count.
    When the count reaches `ACCOUNT_LOCKOUT_MAX_ATTEMPTS`, the account is
    locked out for `ACCOUNT_LOCKOUT_DURATION_SECONDS`.
    """
    if not _enabled() or not _normalize(email):
        return 0

    max_attempts = int(_setting("ACCOUNT_LOCKOUT_MAX_ATTEMPTS", DEFAULT_MAX_ATTEMPTS))
    window = int(_setting("ACCOUNT_LOCKOUT_WINDOW_SECONDS", DEFAULT_WINDOW_SECONDS))
    duration = int(_setting("ACCOUNT_LOCKOUT_DURATION_SECONDS", DEFAULT_LOCKOUT_SECONDS))

    key = _attempts_key(email)
    # Atomicity: cache.add+incr is the standard idiom DRF's SimpleRateThrottle
    # uses for the same problem. add() ensures the TTL is set exactly once.
    cache.add(key, 0, window)
    try:
        count = cache.incr(key)
    except ValueError:
        # incr() raises if the key vanished between add() and incr() (TTL
        # race). Re-seed with 1 and a fresh TTL.
        cache.set(key, 1, window)
        count = 1

    if count >= max_attempts:
        cache.set(_lockout_key(email), 1, duration)
        # Reset the counter so a still-attacking client doesn't keep ticking
        # past max_attempts and inflate logs.
        cache.delete(key)
        logger.warning(
            "account_lockout.triggered",
            extra={
                "event": "account_lockout.triggered",
                "email_hash": _identifier(email),
                "attempts": count,
                "duration_seconds": duration,
                "ip": _client_ip(request),
            },
        )
    else:
        logger.info(
            "account_lockout.failed_attempt",
            extra={
                "event": "account_lockout.failed_attempt",
                "email_hash": _identifier(email),
                "attempts": count,
                "max_attempts": max_attempts,
                "ip": _client_ip(request),
            },
        )
    return count


def clear_attempts(email: str) -> None:
    """
    Called on a successful login to clear the failure counter. The lockout
    flag is intentionally NOT cleared here — a successful login during an
    active lockout should not happen because the lockout gate runs first.
    Use `reset_lockout` for admin-driven unlocks.
    """
    if not _normalize(email):
        return
    cache.delete(_attempts_key(email))


def reset_lockout(email: str, *, actor=None) -> bool:
    """
    Administrative unlock. Clears both the counter and the lockout flag and
    audit-logs the actor. Returns True if anything was cleared.
    """
    if not _normalize(email):
        return False
    cleared_attempts = cache.delete(_attempts_key(email))
    cleared_lockout = cache.delete(_lockout_key(email))
    if cleared_attempts or cleared_lockout:
        logger.warning(
            "account_lockout.admin_reset",
            extra={
                "event": "account_lockout.admin_reset",
                "email_hash": _identifier(email),
                "actor_id": getattr(actor, "id", None),
            },
        )
        return True
    return False


def _client_ip(request) -> str | None:
    if request is None:
        return None
    try:
        from users.utils.request_meta import get_client_ip

        return get_client_ip(request)
    except Exception:
        return None
