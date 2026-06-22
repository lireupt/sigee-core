from django.utils import timezone
from django.conf import settings
from rest_framework.exceptions import ValidationError

from users.models import SchoolYear


class ActiveSchoolYearResolutionError(Exception):
    pass


def get_active_school_year():
    active_qs = SchoolYear.objects.filter(status=SchoolYear.STATUS_ACTIVE)
    active_count = active_qs.count()
    if active_count > 1:
        raise ActiveSchoolYearResolutionError(
            "Configuração inválida: múltiplos anos letivos ativos. Mantenha apenas um."
        )
    if active_count == 1:
        return active_qs.first()

    if not getattr(settings, "REQUIRE_ACTIVE_SCHOOL_YEAR", True):
        today = timezone.localdate()
        fallback = (
            SchoolYear.objects.filter(starts_on__lte=today, ends_on__gte=today)
            .order_by("-starts_on")
            .first()
        )
        if fallback:
            return fallback

    if SchoolYear.objects.exists():
        raise ActiveSchoolYearResolutionError(
            "Nenhum ano letivo está ativo. Use a ação 'Set selected school year as active' "
            "no painel de administração ou execute "
            "'python manage.py activate_school_year <CODE>'."
        )
    raise ActiveSchoolYearResolutionError(
        "Nenhum ano letivo configurado. Crie um ano letivo no painel de administração e ative-o, "
        "ou execute 'python manage.py activate_school_year <CODE> --create "
        "--starts <YYYY-MM-DD> --ends <YYYY-MM-DD>'."
    )


def resolve_school_year(value: str | None = None, value_id: str | None = None):
    code = (value or "").strip()
    raw_id = (value_id or "").strip()
    if raw_id:
        if not raw_id.isdigit():
            raise ValidationError({"school_year_id": "ID de ano letivo inválido."})
        try:
            return SchoolYear.objects.get(pk=int(raw_id))
        except SchoolYear.DoesNotExist:
            raise ValidationError({"school_year_id": "Ano letivo inexistente."})
    if not code:
        return get_active_school_year()
    try:
        return SchoolYear.objects.get(code=code)
    except SchoolYear.DoesNotExist:
        raise ValidationError({"school_year": "Ano letivo inválido."})


def get_effective_school_year(request):
    year_code = (request.query_params.get("school_year") or "").strip()
    year_id = (request.query_params.get("school_year_id") or "").strip()
    try:
        return resolve_school_year(value=year_code, value_id=year_id)
    except ActiveSchoolYearResolutionError as exc:
        raise ValidationError({"school_year": str(exc)})


def resolve_effective_school_year(request):
    """
    Canonical request-level resolver for school-year scoped endpoints.
    Prefers explicit query parameters and falls back to the active year.
    """
    return get_effective_school_year(request)


def apply_school_year_scope(queryset, field_name, request, strict=True):
    """
    Applies a school-year filter to ``queryset`` using the effective request
    context. ``field_name`` should normally point to a SchoolYear FK path
    such as ``school_year`` or ``enrollment__school_year``.

    Supported explicit lookup forms:
    - ``field_name`` -> filters by ``<field_name>__code``
    - ``...__code`` -> filters directly by year code
    - ``...__id`` / ``..._id`` -> filters directly by year id
    """
    try:
        school_year = resolve_effective_school_year(request)
    except ValidationError:
        if strict:
            raise
        return queryset

    if field_name.endswith("__code"):
        return queryset.filter(**{field_name: school_year.code})
    if field_name.endswith("__id") or field_name.endswith("_id"):
        return queryset.filter(**{field_name: school_year.id})
    return queryset.filter(**{f"{field_name}__code": school_year.code})
