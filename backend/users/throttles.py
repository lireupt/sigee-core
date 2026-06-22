from django.conf import settings
from rest_framework.throttling import SimpleRateThrottle


class CompanyLoginThrottle(SimpleRateThrottle):
    """
    Throttle company login attempts per IP + email to avoid cross-account collisions.
    """

    scope = "company_login"

    def get_cache_key(self, request, view):
        ident = self.get_ident(request)
        email = ""
        try:
            if request.method == "POST":
                email = (request.data.get("email") or "").strip().lower()
        except Exception:
            email = ""
        if not email:
            email = "no-email"
        if ident is None:
            ident = "no-ident"
        return f"throttle_company_login:{ident}:{email}"

    def get_rate(self):
        if getattr(settings, "DISABLE_THROTTLING", False):
            return None
        rates = getattr(settings, "REST_FRAMEWORK", {}).get("DEFAULT_THROTTLE_RATES", {})
        return rates.get(self.scope)


class CompanyRefreshThrottle(SimpleRateThrottle):
    """
    Optional throttle for refresh endpoint (per IP).
    """

    scope = "company_refresh"

    def get_cache_key(self, request, view):
        return self.get_ident(request)

    def get_rate(self):
        if getattr(settings, "DISABLE_THROTTLING", False):
            return None
        rates = getattr(settings, "REST_FRAMEWORK", {}).get("DEFAULT_THROTTLE_RATES", {})
        return rates.get(self.scope)


class GoogleLoginThrottle(SimpleRateThrottle):
    """
    Scoped throttle for Google OAuth login attempts (per IP).
    """

    scope = "google_login"

    def get_cache_key(self, request, view):
        return self.get_ident(request)

    def get_rate(self):
        if getattr(settings, "DISABLE_THROTTLING", False):
            return None
        rates = getattr(settings, "REST_FRAMEWORK", {}).get("DEFAULT_THROTTLE_RATES", {})
        return rates.get(self.scope)


class CompanyPasswordResetThrottle(SimpleRateThrottle):
    """
    Throttle password reset requests per IP + email.
    """

    scope = "company_password_reset"

    def get_cache_key(self, request, view):
        ident = self.get_ident(request)
        email = ""
        try:
            if request.method == "POST":
                email = (request.data.get("email") or "").strip().lower()
        except Exception:
            email = ""
        if not email:
            email = "no-email"
        if ident is None:
            ident = "no-ident"
        return f"throttle_company_password_reset:{ident}:{email}"

    def get_rate(self):
        if getattr(settings, "DISABLE_THROTTLING", False):
            return None
        rates = getattr(settings, "REST_FRAMEWORK", {}).get("DEFAULT_THROTTLE_RATES", {})
        return rates.get(self.scope)


class InvitationValidateThrottle(SimpleRateThrottle):
    """
    Throttle invite validation attempts per IP.
    """

    scope = "invitation_validate"

    def get_cache_key(self, request, view):
        return self.get_ident(request)

    def get_rate(self):
        if getattr(settings, "DISABLE_THROTTLING", False):
            return None
        rates = getattr(settings, "REST_FRAMEWORK", {}).get("DEFAULT_THROTTLE_RATES", {})
        return rates.get(self.scope)


class InvitationSessionThrottle(SimpleRateThrottle):
    """
    Throttle invitation session store attempts per IP.
    """

    scope = "invitation_session_store"

    def get_cache_key(self, request, view):
        return self.get_ident(request)

    def get_rate(self):
        if getattr(settings, "DISABLE_THROTTLING", False):
            return None
        rates = getattr(settings, "REST_FRAMEWORK", {}).get("DEFAULT_THROTTLE_RATES", {})
        return rates.get(self.scope)


class CompanyInviteAcceptThrottle(SimpleRateThrottle):
    """
    Throttle company invite accept attempts per IP.
    """

    scope = "company_invite_accept"

    def get_cache_key(self, request, view):
        return self.get_ident(request)

    def get_rate(self):
        if getattr(settings, "DISABLE_THROTTLING", False):
            return None
        rates = getattr(settings, "REST_FRAMEWORK", {}).get("DEFAULT_THROTTLE_RATES", {})
        return rates.get(self.scope)


class CompanyDataLookupThrottle(SimpleRateThrottle):
    """
    Throttle NIF lookup requests per IP to prevent systematic scraping.
    """

    scope = "company_data_lookup"

    def get_cache_key(self, request, view):
        return self.get_ident(request)

    def get_rate(self):
        if getattr(settings, "DISABLE_THROTTLING", False):
            return None
        rates = getattr(settings, "REST_FRAMEWORK", {}).get("DEFAULT_THROTTLE_RATES", {})
        return rates.get(self.scope)


class CompanyPasswordResetConfirmThrottle(SimpleRateThrottle):
    """
    Throttle password reset confirmation attempts per IP.
    """

    scope = "company_password_reset_confirm"

    def get_cache_key(self, request, view):
        return self.get_ident(request)

    def get_rate(self):
        if getattr(settings, "DISABLE_THROTTLING", False):
            return None
        rates = getattr(settings, "REST_FRAMEWORK", {}).get("DEFAULT_THROTTLE_RATES", {})
        return rates.get(self.scope)
