from __future__ import annotations

from collections import defaultdict
from typing import Iterable

from django.contrib.auth import get_user_model

from users.models import CompanyCourseScope, OperationalGroupMembership
from users.services.company_preferences import normalize_requested_course_ids
from users.utils.school_years import get_active_school_year

User = get_user_model()


def _active_super_directors():
    return User.objects.filter(role="super_director", is_active=True)


def _normalize_course_ids(course_ids: Iterable[int] | None) -> list[int]:
    if course_ids is None:
        return []
    return normalize_requested_course_ids(list(course_ids))


def _school_year_id(school_year):
    if school_year is None:
        return None
    return getattr(school_year, "id", school_year)


def _active_school_year_or_none():
    try:
        return get_active_school_year()
    except Exception:
        return None


def _super_directors_for_course_year_pairs(course_year_pairs: Iterable[tuple[int, int]]):
    courses_by_year = defaultdict(set)
    for course_id, school_year_id in course_year_pairs:
        if course_id and school_year_id:
            courses_by_year[int(school_year_id)].add(int(course_id))

    if not courses_by_year:
        return []

    recipient_ids = set()
    for _school_year_id, course_ids in courses_by_year.items():
        recipient_ids.update(
            OperationalGroupMembership.objects.filter(
                role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
                group__is_active=True,
                group__group_courses__course_id__in=course_ids,
                user__role="super_director",
                user__is_active=True,
            ).values_list("user_id", flat=True)
        )

    return list(_active_super_directors().filter(id__in=recipient_ids).distinct())


def get_super_director_recipients_for_company(company, *, school_year=None, course_ids=None):
    """Resolve scoped Super Director recipients for a company event.

    Explicit active company course/year scope is the most reliable signal. If
    it is absent, requested course IDs can scope early pending-company events
    when a school year is available. If neither signal is reliable, keep the
    legacy fallback: all active users whose runtime role is Super Director.
    """

    if company is None:
        return []

    explicit_scope_pairs = list(
        CompanyCourseScope.objects.filter(company=company, is_active=True)
        .values_list("course_id", "school_year_id")
        .distinct()
    )
    if explicit_scope_pairs:
        return _super_directors_for_course_year_pairs(explicit_scope_pairs)

    requested_course_ids = _normalize_course_ids(course_ids)
    if not requested_course_ids:
        requested_course_ids = _normalize_course_ids(getattr(company, "requested_course_ids", None))

    requested_school_year_id = _school_year_id(school_year)
    if requested_course_ids and not requested_school_year_id:
        requested_school_year_id = _school_year_id(_active_school_year_or_none())

    if requested_course_ids and requested_school_year_id:
        return _super_directors_for_course_year_pairs(
            (course_id, requested_school_year_id)
            for course_id in requested_course_ids
        )

    return list(_active_super_directors())


def audit_company_notification_scope_cases():
    from users.models import CompanyProfile

    active_school_year = _active_school_year_or_none()
    rows = []
    companies = CompanyProfile.objects.select_related("user").filter(
        status=CompanyProfile.STATUS_PENDING,
    ).order_by("id")

    for company in companies:
        explicit_scope_pairs = list(
            CompanyCourseScope.objects.filter(company=company, is_active=True)
            .values_list("course_id", "school_year_id")
            .distinct()
        )
        requested_course_ids = _normalize_course_ids(getattr(company, "requested_course_ids", None))
        reasons = []
        recommended_actions = []
        fallback_would_be_used = False

        if explicit_scope_pairs:
            scoped_recipients = _super_directors_for_course_year_pairs(explicit_scope_pairs)
            if not scoped_recipients:
                reasons.append("no_scoped_super_director")
                recommended_actions.append(
                    "Assign an active Super Director supervisor to the company's scoped course/year."
                )
        else:
            reasons.append("no_explicit_company_course_scope")
            if not requested_course_ids:
                reasons.append("no_requested_course_ids")
                recommended_actions.append("Record requested course preferences or create explicit company course scope.")
                fallback_would_be_used = True
            elif active_school_year is None:
                reasons.append("no_active_school_year")
                recommended_actions.append("Activate a school year or create explicit year-aware company course scope.")
                fallback_would_be_used = True
            else:
                scoped_recipients = _super_directors_for_course_year_pairs(
                    (course_id, active_school_year.id)
                    for course_id in requested_course_ids
                )
                if not scoped_recipients:
                    reasons.append("no_scoped_super_director")
                    recommended_actions.append(
                        "Assign an active Super Director supervisor to the requested course/year."
                    )

        if not reasons or reasons == ["no_explicit_company_course_scope"]:
            continue

        rows.append(
            {
                "company": company,
                "company_id": company.id,
                "company_uuid": str(company.uuid),
                "company_name": company.legal_name or company.trade_name or company.nome_empresa or company.user.email,
                "status": company.status,
                "onboarding_submitted": company.onboarding_submitted_at is not None,
                "profile_completed": company.profile_completed,
                "reasons": reasons,
                "recommended_action": " ".join(dict.fromkeys(recommended_actions)),
                "fallback_would_be_used": fallback_would_be_used,
            }
        )

    return rows
