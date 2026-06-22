from datetime import date, datetime

from django.utils import timezone


def infer_academic_year(date_value=None):
    if date_value is None:
        date_value = timezone.now().date()
    year = date_value.year
    if date_value.month >= 9:
        return f"{year}/{year + 1}"
    return f"{year - 1}/{year}"


def normalize_academic_date(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return None


def infer_academic_year_from_values(*values):
    for value in values:
        normalized = normalize_academic_date(value)
        if normalized is not None:
            return infer_academic_year(normalized)
    return infer_academic_year()


def resolve_school_year_from_values(*values):
    from users.models import SchoolYear

    for value in values:
        normalized = normalize_academic_date(value)
        if normalized is None:
            continue
        school_year = (
            SchoolYear.objects.filter(starts_on__lte=normalized, ends_on__gte=normalized)
            .order_by("-starts_on")
            .first()
        )
        if school_year:
            return school_year
        inferred_code = infer_academic_year(normalized)
        school_year = SchoolYear.objects.filter(code=inferred_code).first()
        if school_year:
            return school_year
    return None
