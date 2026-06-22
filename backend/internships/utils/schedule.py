from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal
from datetime import time

from django.core.exceptions import ValidationError
from django.db import transaction


WEEKDAY_ORDER = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
WEEKDAY_CHOICES = [(code, code.title()) for code in WEEKDAY_ORDER]
WEEKDAY_INDEX = {code: index for index, code in enumerate(WEEKDAY_ORDER)}
_STRING_WEEKDAY_ALIASES = {
    "0": "mon",
    "1": "mon",
    "2": "tue",
    "3": "wed",
    "4": "thu",
    "5": "fri",
    "6": "sat",
    "7": "sun",
    "mon": "mon",
    "monday": "mon",
    "segunda": "mon",
    "segunda-feira": "mon",
    "tue": "tue",
    "tues": "tue",
    "tuesday": "tue",
    "ter": "tue",
    "terca": "tue",
    "terça": "tue",
    "terca-feira": "tue",
    "terça-feira": "tue",
    "wed": "wed",
    "weds": "wed",
    "wednesday": "wed",
    "qua": "wed",
    "quarta": "wed",
    "quarta-feira": "wed",
    "thu": "thu",
    "thur": "thu",
    "thurs": "thu",
    "thursday": "thu",
    "qui": "thu",
    "quinta": "thu",
    "quinta-feira": "thu",
    "fri": "fri",
    "friday": "fri",
    "sex": "fri",
    "sexta": "fri",
    "sexta-feira": "fri",
    "sat": "sat",
    "saturday": "sat",
    "sab": "sat",
    "sabado": "sat",
    "sábado": "sat",
    "sun": "sun",
    "sunday": "sun",
    "dom": "sun",
    "domingo": "sun",
}


def _coerce_weekday_code(value) -> str:
    if value is None:
        raise ValidationError("Weekday value is required.")
    if isinstance(value, int):
        if 1 <= value <= 7:
            return WEEKDAY_ORDER[value - 1]
        if 0 <= value <= 6:
            return WEEKDAY_ORDER[value]
        raise ValidationError(f"Unsupported weekday value: {value}.")
    normalized = str(value).strip().lower()
    if not normalized:
        raise ValidationError("Weekday value is required.")
    code = _STRING_WEEKDAY_ALIASES.get(normalized)
    if code:
        return code
    raise ValidationError(f"Unsupported weekday value: {value}.")


def normalize_weekday_list(values: Iterable | None) -> list[str]:
    if not values:
        return []
    seen = set()
    ordered = []
    for item in values:
        code = _coerce_weekday_code(item)
        if code in seen:
            continue
        seen.add(code)
        ordered.append(code)
    return sorted(ordered, key=lambda item: WEEKDAY_INDEX[item])


def normalize_schedule_day_payload(days: Iterable[dict] | None) -> list[dict]:
    normalized_days = []
    if not days:
        return normalized_days
    for raw_day in days:
        if not isinstance(raw_day, dict):
            raise ValidationError("Each schedule day must be an object.")
        weekday = _coerce_weekday_code(raw_day.get("weekday"))
        is_active = bool(raw_day.get("is_active", True))
        expected_hours_raw = raw_day.get("expected_hours", 0)
        if expected_hours_raw in ("", None):
            expected_hours = Decimal("0")
        else:
            expected_hours = Decimal(str(expected_hours_raw))
        if is_active and expected_hours <= 0:
            raise ValidationError({weekday: "Expected hours must be greater than zero for active days."})
        normalized_days.append(
            {
                "weekday": weekday,
                "expected_hours": expected_hours,
                "is_active": is_active,
            }
        )

    normalized_days.sort(key=lambda item: WEEKDAY_INDEX[item["weekday"]])
    deduped = {}
    for item in normalized_days:
        deduped[item["weekday"]] = item
    return [deduped[weekday] for weekday in WEEKDAY_ORDER if weekday in deduped]


def replace_internship_schedule_days(internship, phase: str, days: Iterable[dict] | None):
    from internships.models import InternshipScheduleDay

    normalized_days = normalize_schedule_day_payload(days)
    with transaction.atomic():
        existing_by_weekday = {
            item.weekday: item
            for item in InternshipScheduleDay.objects.select_for_update().filter(
                internship=internship,
                phase=phase,
            )
        }
        touched = set()
        for item in normalized_days:
            weekday = item["weekday"]
            defaults = {
                "expected_hours": item["expected_hours"],
                "is_active": item["is_active"],
            }
            row = existing_by_weekday.get(weekday)
            if row is None:
                InternshipScheduleDay.objects.create(
                    internship=internship,
                    phase=phase,
                    weekday=weekday,
                    **defaults,
                )
            else:
                dirty = []
                for field, value in defaults.items():
                    if getattr(row, field) != value:
                        setattr(row, field, value)
                        dirty.append(field)
                if dirty:
                    row.full_clean()
                    row.save(update_fields=dirty + ["updated_at"])
            touched.add(weekday)

        InternshipScheduleDay.objects.filter(
            internship=internship,
            phase=phase,
        ).exclude(weekday__in=touched).update(is_active=False)

    return get_internship_schedule_days(internship, phase)


def get_internship_schedule_days(internship, phase: str) -> list[dict]:
    from internships.models import InternshipScheduleDay

    rows = list(
        InternshipScheduleDay.objects.filter(internship=internship, phase=phase).order_by("weekday")
    )
    if rows:
        rows.sort(key=lambda item: WEEKDAY_INDEX[item.weekday])
        return [
            {
                "weekday": row.weekday,
                "expected_hours": float(row.expected_hours),
                "is_active": row.is_active,
            }
            for row in rows
        ]

    weekdays_field = getattr(internship, f"{phase}_weekdays", None) or []
    normalized_weekdays = normalize_weekday_list(weekdays_field)
    total_minutes = getattr(internship, f"{phase}_total_minutes", None)
    daily_minutes = None
    if phase == "suggested":
        daily_minutes = getattr(internship, "suggested_daily_minutes", None)
    elif getattr(internship, f"{phase}_time_start", None) and getattr(internship, f"{phase}_time_end", None):
        start = getattr(internship, f"{phase}_time_start")
        end = getattr(internship, f"{phase}_time_end")
        if isinstance(start, str):
            start = time.fromisoformat(start)
        if isinstance(end, str):
            end = time.fromisoformat(end)
        break_minutes = int(getattr(internship, f"{phase}_break_minutes", 0) or 0)
        daily_minutes = int(((end.hour * 60 + end.minute) - (start.hour * 60 + start.minute)) - break_minutes)

    if normalized_weekdays and daily_minutes and daily_minutes > 0:
        expected_hours = round(daily_minutes / 60, 2)
        return [{"weekday": code, "expected_hours": expected_hours, "is_active": True} for code in normalized_weekdays]

    if normalized_weekdays and total_minutes and len(normalized_weekdays) > 0:
        expected_hours = round((int(total_minutes) / len(normalized_weekdays)) / 60, 2)
        return [{"weekday": code, "expected_hours": expected_hours, "is_active": True} for code in normalized_weekdays]

    return []


def get_total_weekly_expected_hours(internship, phase: str) -> float:
    days = get_internship_schedule_days(internship, phase)
    return round(sum(float(item["expected_hours"]) for item in days if item.get("is_active")), 2)
