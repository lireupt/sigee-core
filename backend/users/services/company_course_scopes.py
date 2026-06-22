from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from rest_framework.exceptions import ValidationError as DRFValidationError

from users.models import (
    CompanyCourse,
    CompanyCourseScope,
    CompanyProfile,
    DirectorCourse,
    OperationalGroupMembership,
    SchoolYear,
)
from users.services.company_preferences import normalize_requested_course_ids
from users.utils.school_years import (
    ActiveSchoolYearResolutionError,
    get_active_school_year,
    get_effective_school_year,
)


def _school_year_id(school_year):
    if school_year is None:
        return None
    return getattr(school_year, "id", school_year)


def _normalize_school_year(school_year):
    if school_year is None or hasattr(school_year, "code"):
        return school_year
    if isinstance(school_year, int):
        return SchoolYear.objects.filter(pk=school_year).first()
    value = str(school_year).strip()
    if not value:
        return None
    if value.isdigit():
        return SchoolYear.objects.filter(pk=int(value)).first()
    return SchoolYear.objects.filter(code=value).first()


def _get_explicit_school_year_from_request(request):
    if request is None:
        return None
    query_params = getattr(request, "query_params", None)
    if query_params is not None:
        explicit = query_params.get("school_year_id") or query_params.get("school_year")
        year = _normalize_school_year(explicit)
        if explicit is not None and year is None:
            raise ValidationError("Ano letivo inválido.")
        if year is not None:
            return year
    data = getattr(request, "data", None)
    if data is not None:
        explicit = data.get("school_year_id") or data.get("school_year")
        year = _normalize_school_year(explicit)
        if explicit is not None and year is None:
            raise ValidationError("Ano letivo inválido.")
        if year is not None:
            return year
    return None


def resolve_company_scope_school_year(*, request=None, school_year=None, allow_active_fallback=True):
    explicit_school_year = _normalize_school_year(school_year)
    if school_year is not None:
        if explicit_school_year is None:
            raise ValidationError("Ano letivo inválido.")
        return explicit_school_year
    explicit_request_year = _get_explicit_school_year_from_request(request)
    if explicit_request_year is not None:
        return explicit_request_year
    if request is not None:
        try:
            return get_effective_school_year(request)
        except DRFValidationError:
            pass
    if allow_active_fallback:
        try:
            return get_active_school_year()
        except ActiveSchoolYearResolutionError:
            pass
    raise ValidationError("Ano letivo obrigatório para gerir o âmbito da empresa.")


def company_course_allowed(*, company, course, school_year=None):
    year_id = _school_year_id(school_year)
    if year_id:
        scoped_qs = CompanyCourseScope.objects.filter(
            company=company,
            course=course,
            school_year_id=year_id,
        )
        if scoped_qs.exists():
            return scoped_qs.filter(is_active=True).exists()

    # Legacy fallback during migration: only used when no year-aware scope exists
    # yet for the requested company/course/year combination.
    return CompanyCourse.objects.filter(company=company, course=course, is_active=True).exists()


def get_company_course_entries(*, company, school_year=None):
    year_id = _school_year_id(school_year)
    if year_id:
        scoped_qs = CompanyCourseScope.objects.filter(
            company=company,
            school_year_id=year_id,
        ).select_related("course").order_by("course__name")
        if scoped_qs.exists():
            return [
                {
                    "id": item.course_id,
                    "name": item.course.name,
                    "code": item.course.code,
                    "is_active": item.is_active,
                    "notes": item.notes or "",
                }
                for item in scoped_qs
            ]

    legacy_qs = CompanyCourse.objects.filter(company=company).select_related("course").order_by("course__name")
    return [
        {
            "id": item.course_id,
            "name": item.course.name,
            "code": item.course.code,
            "is_active": item.is_active,
            "notes": item.notes or "",
        }
        for item in legacy_qs
    ]


def _director_label(user):
    if not user:
        return "Diretor"
    full_name = (user.get_full_name() or "").strip()
    return full_name or user.email or user.username or f"Utilizador {user.pk}"


def _serialize_director(user):
    return {
        "id": user.pk,
        "name": _director_label(user),
        "email": (user.email or "").strip(),
    }


def get_company_authorized_course_director_entries(*, company, school_year=None):
    year = _normalize_school_year(school_year)
    course_entries = [
        entry
        for entry in get_company_course_entries(company=company, school_year=year)
        if entry.get("is_active")
    ]
    if not course_entries:
        return []

    user_model = get_user_model()
    rows = []
    for entry in course_entries:
        course_id = entry["id"]
        group_directors = list(
            user_model.objects.filter(
                operational_group_memberships__role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
                operational_group_memberships__group__is_active=True,
                operational_group_memberships__group__group_courses__course_id=course_id,
            )
            .order_by("first_name", "last_name", "email", "id")
            .distinct()
        )

        directors = group_directors
        if not directors:
            legacy_director_links = DirectorCourse.objects.filter(
                course_id=course_id,
                is_active=True,
            ).select_related("director__user")
            if year is not None:
                legacy_director_links = legacy_director_links.filter(
                    Q(school_year=year) | Q(school_year__isnull=True)
                )

            legacy_by_id = {}
            for link in legacy_director_links:
                user = getattr(link.director, "user", None)
                if user is not None:
                    legacy_by_id[user.pk] = user
            directors = [
                legacy_by_id[key]
                for key in sorted(
                    legacy_by_id,
                    key=lambda director_id: (
                        (legacy_by_id[director_id].first_name or "").lower(),
                        (legacy_by_id[director_id].last_name or "").lower(),
                        (legacy_by_id[director_id].email or "").lower(),
                        director_id,
                    ),
                )
            ]

        rows.append(
            {
                **entry,
                "directors": [_serialize_director(user) for user in directors],
            }
        )

    return rows


def write_company_course_scopes(*, company, updates, school_year, replace=False):
    year_id = _school_year_id(school_year)
    if not year_id:
        raise ValidationError("Ano letivo obrigatório para gerir o âmbito da empresa.")

    course_ids = []
    with transaction.atomic():
        for item in updates:
            course = item["course"]
            course_ids.append(course.id)
            is_active = item.get("is_active", True)
            notes = item.get("notes", "")
            CompanyCourseScope.objects.update_or_create(
                company=company,
                course=course,
                school_year_id=year_id,
                defaults={
                    "is_active": is_active,
                    "notes": notes,
                },
            )
            # Legacy mirror stays additive for backward compatibility. Editing
            # one school year must not globally deactivate the company-course
            # relation for other school years.
            if is_active:
                CompanyCourse.objects.update_or_create(
                    company=company,
                    course=course,
                    defaults={
                        "is_active": True,
                        "notes": notes,
                    },
                )

        if replace:
            CompanyCourseScope.objects.filter(
                company=company,
                school_year_id=year_id,
            ).exclude(course_id__in=course_ids).update(is_active=False)

    return course_ids


def filter_companies_by_course_scope(queryset, *, course_ids, school_year=None, include_unscoped=False):
    if not course_ids:
        return queryset.none()

    year_id = _school_year_id(school_year)
    if not year_id:
        filters = Q(company_courses__course_id__in=course_ids, company_courses__is_active=True)
        if include_unscoped:
            has_active_links = CompanyCourse.objects.filter(company_id=OuterRef("pk"), is_active=True)
            queryset = queryset.annotate(has_active_company_courses=Exists(has_active_links))
            filters |= Q(has_active_company_courses=False)
        return queryset.filter(filters).distinct()

    has_year_scopes = CompanyCourseScope.objects.filter(
        company_id=OuterRef("pk"),
        school_year_id=year_id,
    )
    has_matching_year_scope = CompanyCourseScope.objects.filter(
        company_id=OuterRef("pk"),
        school_year_id=year_id,
        course_id__in=course_ids,
        is_active=True,
    )
    has_active_legacy_links = CompanyCourse.objects.filter(company_id=OuterRef("pk"), is_active=True)
    has_matching_legacy_link = CompanyCourse.objects.filter(
        company_id=OuterRef("pk"),
        course_id__in=course_ids,
        is_active=True,
    )

    queryset = queryset.annotate(
        has_year_aware_company_scope=Exists(has_year_scopes),
        has_matching_year_aware_scope=Exists(has_matching_year_scope),
        has_active_legacy_company_courses=Exists(has_active_legacy_links),
        has_matching_legacy_company_course=Exists(has_matching_legacy_link),
    )

    filters = Q(has_matching_year_aware_scope=True) | Q(
        has_year_aware_company_scope=False,
        has_matching_legacy_company_course=True,
    )
    if include_unscoped:
        filters |= Q(
            has_year_aware_company_scope=False,
            has_active_legacy_company_courses=False,
        )
    return queryset.filter(filters).distinct()


def filter_companies_for_director_visibility(queryset, *, course_ids, school_year=None):
    """
    Directors need to see:
    - companies already inside their approved scope
    - companies that requested one of their courses
    - pending companies that still have no explicit scope, so they can be reviewed
    """
    if not course_ids:
        return queryset.none()

    normalized_course_ids = {int(course_id) for course_id in course_ids}
    scoped_ids = set(
        filter_companies_by_course_scope(
            queryset,
            course_ids=normalized_course_ids,
            school_year=school_year,
            include_unscoped=False,
        ).values_list("pk", flat=True)
    )

    year_id = _school_year_id(school_year)
    has_year_scopes = CompanyCourseScope.objects.filter(
        company_id=OuterRef("pk"),
        school_year_id=year_id,
    ) if year_id else CompanyCourseScope.objects.none()
    has_active_legacy_links = CompanyCourse.objects.filter(
        company_id=OuterRef("pk"),
        is_active=True,
    )

    review_ids = set()
    candidates = (
        queryset.exclude(pk__in=scoped_ids)
        .annotate(
            has_year_aware_scope=Exists(has_year_scopes),
            has_active_legacy_company_courses=Exists(has_active_legacy_links),
        )
        .values("pk", "status", "requested_course_ids", "has_year_aware_scope", "has_active_legacy_company_courses")
    )
    for company in candidates:
        requested_ids = set(normalize_requested_course_ids(company.get("requested_course_ids") or []))
        if requested_ids:
            if requested_ids & normalized_course_ids:
                review_ids.add(company["pk"])
            continue

        if (
            company["status"] == CompanyProfile.STATUS_PENDING
            and not company.get("has_year_aware_scope", False)
            and not company.get("has_active_legacy_company_courses", False)
        ):
            review_ids.add(company["pk"])

    visible_ids = scoped_ids | review_ids
    if not visible_ids:
        return queryset.none()
    return queryset.filter(pk__in=visible_ids).distinct()
