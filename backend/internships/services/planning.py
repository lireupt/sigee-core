from __future__ import annotations

import math
from datetime import date, time, timedelta

from internships.models import Internship, InternshipAssignment, InternshipDailyLogEntry, InternshipExpectedLogDay
from internships.utils.schedule import get_internship_schedule_days, normalize_weekday_list


def compute_daily_minutes(*, time_start, time_end, break_minutes) -> int | None:
    if not time_start or not time_end:
        return None
    if isinstance(time_start, str):
        time_start = time.fromisoformat(time_start)
    if isinstance(time_end, str):
        time_end = time.fromisoformat(time_end)
    start_minutes = (time_start.hour * 60) + time_start.minute
    end_minutes = (time_end.hour * 60) + time_end.minute
    return max(int(end_minutes - start_minutes) - int(break_minutes or 0), 0)


def compute_required_workdays(*, required_total_minutes, daily_minutes) -> int | None:
    daily = int(daily_minutes or 0)
    required = int(required_total_minutes or 0)
    if daily <= 0 or required <= 0:
        return None
    return int(math.ceil(required / daily))


def compute_projected_end_date(*, start_date, weekdays, required_total_minutes, daily_minutes) -> date | None:
    if not start_date:
        return None
    if isinstance(start_date, str):
        start_date = date.fromisoformat(start_date)

    workdays_needed = compute_required_workdays(
        required_total_minutes=required_total_minutes,
        daily_minutes=daily_minutes,
    )
    if not workdays_needed:
        return None

    normalized_weekdays = normalize_weekday_list(weekdays or [])
    weekday_map = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
    allowed = {weekday_map.get(day) for day in normalized_weekdays if day in weekday_map}
    if not allowed:
        return None

    current = start_date
    counted = 0
    while True:
        if current.weekday() in allowed:
            counted += 1
            if counted >= workdays_needed:
                return current
        current = current + timedelta(days=1)


def _resolved_value(internship: Internship, field: str, overrides: dict | None):
    if overrides and field in overrides:
        return overrides[field]
    return getattr(internship, field)


def resolve_final_schedule_days(*, internship: Internship, overrides: dict | None = None) -> list[dict]:
    if overrides and "final_days" in overrides:
        return list(overrides.get("final_days") or [])

    if overrides and "final_weekdays" in overrides:
        weekdays = normalize_weekday_list(overrides.get("final_weekdays") or [])
        daily_minutes = _resolved_value(internship, "final_total_minutes", overrides)
        if daily_minutes in (None, 0):
            daily_minutes = compute_daily_minutes(
                time_start=_resolved_value(internship, "final_time_start", overrides),
                time_end=_resolved_value(internship, "final_time_end", overrides),
                break_minutes=_resolved_value(internship, "final_break_minutes", overrides),
            )
        expected_hours = round((int(daily_minutes or 0) / 60), 2) if weekdays and daily_minutes else 0
        return [
            {"weekday": weekday, "expected_hours": expected_hours, "is_active": True}
            for weekday in weekdays
        ]

    return get_internship_schedule_days(internship, "final")


def get_final_planning_state(*, internship: Internship, overrides: dict | None = None) -> dict:
    final_start_date = _resolved_value(internship, "final_start_date", overrides)
    final_end_date = _resolved_value(internship, "final_end_date", overrides)
    final_time_start = _resolved_value(internship, "final_time_start", overrides)
    final_time_end = _resolved_value(internship, "final_time_end", overrides)
    final_break_minutes = _resolved_value(internship, "final_break_minutes", overrides)
    final_total_minutes = _resolved_value(internship, "final_total_minutes", overrides)
    required_total_minutes = _resolved_value(internship, "required_total_minutes", overrides)
    final_days = resolve_final_schedule_days(internship=internship, overrides=overrides)
    active_days = [item for item in final_days if item.get("is_active")]

    reasons: list[str] = []

    if not final_start_date:
        reasons.append("Falta definir a data de início final.")
    if not final_end_date:
        reasons.append("Falta definir a data de fim final.")
    if final_start_date and final_end_date and final_end_date < final_start_date:
        reasons.append("A data de fim final tem de ser igual ou posterior à data de início.")
    if not active_days:
        reasons.append("Falta definir pelo menos um dia ativo no planeamento final.")
    if not final_time_start:
        reasons.append("Falta definir a hora de início final.")
    if not final_time_end:
        reasons.append("Falta definir a hora de fim final.")
    if final_time_start and final_time_end and final_time_end <= final_time_start:
        reasons.append("A hora de fim final tem de ser posterior à hora de início.")
    if final_total_minutes in (None, 0):
        reasons.append("Falta definir o total diário final em minutos.")
    if required_total_minutes in (None, 0):
        reasons.append("Falta definir o total obrigatório do estágio em minutos.")

    window_minutes = compute_daily_minutes(
        time_start=final_time_start,
        time_end=final_time_end,
        break_minutes=final_break_minutes,
    )
    if (
        window_minutes is not None
        and final_total_minutes not in (None, 0)
        and int(final_total_minutes) != int(window_minutes)
    ):
        reasons.append("O total diário final tem de ser coerente com o horário e a pausa definidos.")

    return {
        "is_complete": len(reasons) == 0,
        "reasons": reasons,
        "has_active_days": bool(active_days),
        "active_days_count": len(active_days),
        "window_minutes": window_minutes,
        "final_days": final_days,
    }


def internship_has_accepted_assignment(*, internship: Internship) -> bool:
    return internship.assignments.filter(status=InternshipAssignment.STATUS_ACCEPTED).exists()


def internship_has_real_daily_log_execution(*, internship: Internship) -> bool:
    return InternshipDailyLogEntry.objects.filter(assignment__internship=internship).exists()


def get_internship_planning_readiness(*, internship: Internship, overrides: dict | None = None) -> dict:
    final_state = get_final_planning_state(internship=internship, overrides=overrides)
    has_accepted_assignment = internship_has_accepted_assignment(internship=internship)
    ready_for_daily_log = final_state["is_complete"] and has_accepted_assignment
    if not final_state["is_complete"]:
        status = "final_pending"
    elif ready_for_daily_log:
        status = "ready_for_daily_log"
    else:
        status = "validated"

    reasons = list(final_state["reasons"])
    if final_state["is_complete"] and not has_accepted_assignment:
        reasons.append("O planeamento final está validado, mas ainda não existe uma atribuição aceite.")

    return {
        "status": status,
        "final_planning_complete": final_state["is_complete"],
        "has_accepted_assignment": has_accepted_assignment,
        "ready_for_daily_log": ready_for_daily_log,
        "reasons": reasons,
    }


def compute_remaining_projected_end_date(
    *,
    internship: Internship,
    approved_minutes: int,
    assignment: InternshipAssignment | None = None,
) -> date | None:
    """Return the projected end date based on the hours still remaining.

    Strategy (in order):
    1. Use the concrete InternshipExpectedLogDay calendar when available — it
       already encodes schedule changes, compensation days, excused/not-required
       days, and variable hours per day.
    2. Fall back to a schedule-based forward scan using the per-weekday hours
       map (handles variable daily hours correctly).

    Returns None when the internship is already complete or no schedule exists.
    """
    required = int(getattr(internship, "required_total_minutes", 0) or 0)
    remaining = max(required - int(approved_minutes or 0), 0)
    if remaining <= 0:
        return None

    today = date.today()
    weekday_map = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}

    # ── Step 1: concrete calendar from InternshipExpectedLogDay ────────────
    # Only future days that still require work (pending or submitted).
    # Excused and not_required days are excluded by their status.
    expected_qs = InternshipExpectedLogDay.objects.filter(
        assignment__internship=internship,
        assignment__status=InternshipAssignment.STATUS_ACCEPTED,
        expected_date__gte=today,
        status__in=[
            InternshipExpectedLogDay.STATUS_PENDING,
            InternshipExpectedLogDay.STATUS_SUBMITTED,
        ],
    )
    if assignment is not None:
        expected_qs = expected_qs.filter(assignment=assignment)

    future_days = list(expected_qs.order_by("expected_date").values("expected_date", "expected_hours"))

    accumulated = 0
    last_date: date | None = None
    for day in future_days:
        accumulated += int(float(day["expected_hours"] or 0) * 60)
        last_date = day["expected_date"]
        if accumulated >= remaining:
            return last_date

    # Not enough expected days generated yet — proceed with schedule-based scan.
    minutes_still_needed = remaining - accumulated
    start_from = (last_date + timedelta(days=1)) if last_date is not None else today

    # ── Step 2: schedule-based scan with per-weekday hours map ─────────────
    final_days = resolve_final_schedule_days(internship=internship)
    active_days = [item for item in final_days if item.get("is_active")]
    if not active_days:
        return None

    day_minutes: dict[int, int] = {}
    for item in active_days:
        wd = weekday_map.get(item["weekday"])
        if wd is not None:
            mins = int(float(item.get("expected_hours") or 0) * 60)
            if mins > 0:
                day_minutes[wd] = mins

    if not day_minutes:
        return None

    current = start_from
    scan_accumulated = 0
    for _ in range(10_000):
        mins = day_minutes.get(current.weekday(), 0)
        if mins > 0:
            scan_accumulated += mins
            if scan_accumulated >= minutes_still_needed:
                return current
        current += timedelta(days=1)

    return None


def build_final_planning_signature(*, internship: Internship, overrides: dict | None = None) -> tuple:
    final_days = tuple(
        (
            item.get("weekday"),
            round(float(item.get("expected_hours") or 0), 4),
            bool(item.get("is_active")),
        )
        for item in resolve_final_schedule_days(internship=internship, overrides=overrides)
    )
    return (
        _resolved_value(internship, "final_start_date", overrides),
        _resolved_value(internship, "final_end_date", overrides),
        _resolved_value(internship, "final_time_start", overrides),
        _resolved_value(internship, "final_time_end", overrides),
        int(_resolved_value(internship, "final_break_minutes", overrides) or 0),
        int(_resolved_value(internship, "final_total_minutes", overrides) or 0),
        int(_resolved_value(internship, "required_total_minutes", overrides) or 0),
        final_days,
    )


FINAL_PLANNING_FIELDS = (
    "planned_start_date",
    "required_total_minutes",
    "final_start_date",
    "final_end_date",
    "final_weekdays",
    "final_time_start",
    "final_time_end",
    "final_break_minutes",
    "final_total_minutes",
    "final_days",
)


def _json_value(value):
    if isinstance(value, (date, time)):
        return value.isoformat()
    return value


def build_final_planning_snapshot(*, internship: Internship, overrides: dict | None = None) -> dict:
    snapshot = {}
    for field in FINAL_PLANNING_FIELDS:
        if field == "final_days":
            value = resolve_final_schedule_days(internship=internship, overrides=overrides)
        else:
            value = _resolved_value(internship, field, overrides)
        if isinstance(value, list):
            snapshot[field] = [
                {key: _json_value(item_value) for key, item_value in item.items()} if isinstance(item, dict)
                else _json_value(item)
                for item in value
            ]
        else:
            snapshot[field] = _json_value(value)
    return snapshot
