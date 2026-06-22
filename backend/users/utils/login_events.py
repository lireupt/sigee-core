from users.models import LoginEvent
from users.utils.request_meta import get_client_ip, get_user_agent


def record_login_event(request, user, method, success, failure_reason=None, source=None):
    LoginEvent.objects.create(
        user=user,
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
        method=method,
        success=success,
        failure_reason=failure_reason or "",
        source=source or "",
    )
