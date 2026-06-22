from django.shortcuts import render
from django.http import JsonResponse
from django.db import connections
from core.institution.config import get_platform_name

def welcome_view(request):
    return render(request, "welcome.html", {"platform_name": get_platform_name()})


def health_view(_request):
    db_ok = True
    try:
        with connections["default"].cursor() as cursor:
            cursor.execute("SELECT 1")
    except Exception:
        db_ok = False

    status = "ok" if db_ok else "error"
    return JsonResponse({"status": status, "db": db_ok}, status=200 if db_ok else 503)
