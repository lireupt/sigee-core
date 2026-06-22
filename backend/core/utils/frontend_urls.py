from typing import Optional, Union
from urllib.parse import urlencode

from django.conf import settings


def _base_url() -> str:
    base_url = (getattr(settings, "FRONTEND_BASE_URL", "") or "").strip()
    return base_url.rstrip("/") if base_url else ""


def frontend_join(path: str) -> str:
    base_url = _base_url()
    normalized_path = (path or "").strip()
    if not normalized_path.startswith("/"):
        normalized_path = f"/{normalized_path}"
    if base_url:
        return f"{base_url}{normalized_path}"
    return normalized_path


def invite_director_url(token: str) -> str:
    return frontend_join(f"/invite/{token}")


def invite_student_url(token: str) -> str:
    return frontend_join(f"/invite/{token}")


def invite_company_url(token: str) -> str:
    return frontend_join(f"/company/invite/{token}")


def invite_tutor_url(token: str) -> str:
    return frontend_join(f"/tutor/invite/{token}")


def password_reset_url(token: str, uid: Optional[str] = None) -> str:
    if uid:
        query = urlencode({"uid": uid, "token": token})
        return f"{frontend_join('/company/reset-password')}?{query}"
    return frontend_join(f"/reset-password/{token}")


def email_confirm_url(key: str) -> str:
    return frontend_join(f"/confirm-email/{key}")


def company_approved_url(company_id: Optional[Union[str, int]] = None) -> str:
    return frontend_join("/company/dashboard")


def account_activated_url() -> str:
    return frontend_join("/login")
