from django.conf import settings


def maybe_add_token_prefix(extra: dict, token) -> dict:
    if not settings.DEBUG:
        return extra
    if not token:
        return extra
    extra["token_prefix"] = str(token)[:6]
    return extra
