"""Canonical internship progress metrics.

Mainline internship tracking now uses ``InternshipDailyLog`` as the source of
truth for submitted and approved progress. ``TimesheetEntry`` remains available
only as a legacy fallback for historical records where no daily-log activity
exists yet.
"""

from django.db.models import Case, Exists, ExpressionWrapper, F, IntegerField, OuterRef, Q, Subquery, Sum, Value, When
from django.db.models.functions import Coalesce

from internships.models import InternshipDailyLog, TimesheetEntry


def assignment_required_minutes(assignment):
    internship = getattr(assignment, "internship", None)
    enrollment = getattr(assignment, "enrollment", None)
    internship_required = int(getattr(internship, "required_total_minutes", 0) or 0)
    enrollment_required = int(getattr(enrollment, "required_total_minutes", 0) or 0)
    return internship_required or enrollment_required or 0


def assignment_has_daily_log_activity(assignment):
    daily_log = getattr(assignment, "daily_log", None)
    if daily_log is None:
        return False
    return (
        int(getattr(daily_log, "submitted_hours", 0) or 0) > 0
        or int(getattr(daily_log, "approved_hours", 0) or 0) > 0
    )


def assignment_progress_snapshot(assignment):
    """Return canonical progress for one assignment.

    Daily-log totals always win when the assignment already has daily-log
    activity. Legacy timesheets are used only as compatibility fallback for
    historical assignments with no canonical daily-log activity yet.
    """

    daily_log = getattr(assignment, "daily_log", None)
    if assignment_has_daily_log_activity(assignment):
        submitted_minutes = int(getattr(daily_log, "submitted_hours", 0) or 0) * 60
        approved_minutes = int(getattr(daily_log, "approved_hours", 0) or 0) * 60
        return {
            "submitted_minutes": submitted_minutes,
            "approved_minutes": approved_minutes,
            "required_minutes": assignment_required_minutes(assignment),
            "source": "daily_log",
        }

    student = getattr(getattr(getattr(assignment, "enrollment", None), "student_profile", None), "user", None)
    internship = getattr(assignment, "internship", None)
    school_year_code = getattr(getattr(getattr(assignment, "enrollment", None), "school_year", None), "code", "") or ""
    if not student or not internship:
        return {
            "submitted_minutes": 0,
            "approved_minutes": 0,
            "required_minutes": assignment_required_minutes(assignment),
            "source": "none",
        }

    timesheet_qs = TimesheetEntry.objects.filter(
        internship=internship,
        student=student,
    )
    if school_year_code:
        timesheet_qs = timesheet_qs.filter(academic_year=school_year_code)

    aggregates = timesheet_qs.aggregate(
        submitted_total=Sum("total_minutes"),
        approved_total=Sum("total_minutes", filter=Q(status=TimesheetEntry.STATUS_APPROVED)),
    )
    return {
        "submitted_minutes": int(aggregates.get("submitted_total") or 0),
        "approved_minutes": int(aggregates.get("approved_total") or 0),
        "required_minutes": assignment_required_minutes(assignment),
        "source": "legacy_timesheet",
    }


def assignment_progress_annotation_expressions(*, school_year_code=None):
    timesheet_filters = {
        "internship_id": OuterRef("internship_id"),
        "student_id": OuterRef("enrollment__student_profile__user_id"),
    }
    if school_year_code:
        timesheet_filters["academic_year"] = school_year_code

    approved_timesheet_subquery = (
        TimesheetEntry.objects.filter(
            **timesheet_filters,
            status=TimesheetEntry.STATUS_APPROVED,
        )
        .values("internship_id")
        .annotate(total=Sum("total_minutes"))
        .values("total")[:1]
    )
    logged_timesheet_subquery = (
        TimesheetEntry.objects.filter(**timesheet_filters)
        .values("internship_id")
        .annotate(total=Sum("total_minutes"))
        .values("total")[:1]
    )

    daily_log_queryset = InternshipDailyLog.objects.filter(assignment_id=OuterRef("pk"))
    daily_log_activity_exists = Exists(
        daily_log_queryset.filter(Q(submitted_hours__gt=0) | Q(approved_hours__gt=0))
    )
    daily_log_approved_minutes = ExpressionWrapper(
        Coalesce(Subquery(daily_log_queryset.values("approved_hours")[:1], output_field=IntegerField()), Value(0)) * Value(60),
        output_field=IntegerField(),
    )
    daily_log_logged_minutes = ExpressionWrapper(
        Coalesce(Subquery(daily_log_queryset.values("submitted_hours")[:1], output_field=IntegerField()), Value(0)) * Value(60),
        output_field=IntegerField(),
    )

    return {
        "approved_minutes_progress": Case(
            When(daily_log_activity_exists, then=daily_log_approved_minutes),
            default=Coalesce(Subquery(approved_timesheet_subquery, output_field=IntegerField()), Value(0)),
            output_field=IntegerField(),
        ),
        "logged_minutes_progress": Case(
            When(daily_log_activity_exists, then=daily_log_logged_minutes),
            default=Coalesce(Subquery(logged_timesheet_subquery, output_field=IntegerField()), Value(0)),
            output_field=IntegerField(),
        ),
    }


def daily_log_progress_totals_by_year(student):
    rows = (
        InternshipDailyLog.objects.filter(student=student)
        .filter(Q(submitted_hours__gt=0) | Q(approved_hours__gt=0))
        .values("school_year__code")
        .annotate(
            submitted_minutes_total=Sum(ExpressionWrapper(F("submitted_hours") * Value(60), output_field=IntegerField())),
            approved_minutes_total=Sum(ExpressionWrapper(F("approved_hours") * Value(60), output_field=IntegerField())),
        )
    )
    return {
        row["school_year__code"] or "": {
            "submitted_minutes": int(row["submitted_minutes_total"] or 0),
            "approved_minutes": int(row["approved_minutes_total"] or 0),
        }
        for row in rows
    }
