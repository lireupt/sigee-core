from __future__ import annotations

import logging
from typing import Iterable, Optional, Sequence

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from core.utils.frontend_urls import frontend_join
from users.emails.service import send_transactional_email
from users.models import (
    Notification,
    OperationalGroupCourse,
    OperationalGroupCourseDirectorAssignment,
    OperationalGroupMembership,
    SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES,
)
from users.services.acting_context import DIRECTOR_CONTEXT
from users.services.notification_types import ASSIGNMENT_OPERATIONAL_TYPES, NotificationType
from users.utils.course_scopes import (
    filter_queryset_by_course_scope_entries,
    get_course_scope_entries_for_context,
)

User = get_user_model()
logger = logging.getLogger(__name__)


def course_manager_users(*, course, school_year, curricular_year=None) -> list[User]:
    if not course or not school_year:
        return []
    # OperationalGroup is the canonical scoped source for director and
    # super-director recipients. DirectorCourse is intentionally not used for
    # actionable operational notifications.
    group_course_scope = OperationalGroupCourse.objects.filter(
        course=course,
        group__is_active=True,
    )
    supervisor_memberships = OperationalGroupMembership.objects.filter(
        group_id__in=group_course_scope.values("group_id"),
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    director_assignment_ids = set()
    if curricular_year is not None:
        if curricular_year not in SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES:
            supervisor_ids = supervisor_memberships.values_list("user_id", flat=True)
            return list(User.objects.filter(id__in=set(supervisor_ids), is_active=True).distinct())
        director_assignment_ids = set(
            OperationalGroupCourseDirectorAssignment.objects.filter(
                group_course__in=group_course_scope,
                curricular_year__value=curricular_year,
                is_active=True,
                status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
                class_group__school_year=school_year,
                group_course__group__memberships__user_id=F("director_id"),
                group_course__group__memberships__role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
            ).values_list("director_id", flat=True)
        )
    else:
        director_assignment_ids = set(
            OperationalGroupCourseDirectorAssignment.objects.filter(
                group_course__in=group_course_scope,
                is_active=True,
                status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
                class_group__school_year=school_year,
                curricular_year__value__in=SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES,
                group_course__group__memberships__user_id=F("director_id"),
                group_course__group__memberships__role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
            ).values_list("director_id", flat=True)
        )
    supervisor_ids = supervisor_memberships.values_list("user_id", flat=True)
    recipient_ids = set(supervisor_ids).union(director_assignment_ids)
    return list(User.objects.filter(id__in=recipient_ids, is_active=True).distinct())


def user_has_current_operational_assignment_scope(user, assignment) -> bool:
    if not user or not getattr(user, "is_authenticated", False) or assignment is None:
        return False
    if getattr(user, "is_staff", False):
        return True
    enrollment = getattr(assignment, "enrollment", None)
    school_year = getattr(enrollment, "school_year", None)
    if not enrollment or not school_year or getattr(school_year, "status", None) != "active":
        return False
    role = getattr(user, "role", None)
    if role == "super_director":
        return True
    if role not in {"director", "course_director"}:
        return False
    scope_entries = get_course_scope_entries_for_context(
        user,
        DIRECTOR_CONTEXT,
        school_year=getattr(school_year, "code", school_year),
    )
    if scope_entries is None:
        return True
    if not scope_entries:
        return False
    from users.models import StudentEnrollment

    return filter_queryset_by_course_scope_entries(
        StudentEnrollment.objects.filter(pk=enrollment.pk),
        scope_entries,
        course_field="course_id",
        curricular_year_field="curricular_year",
        class_group_ref_field="class_group_ref_id",
        class_group_field="class_group",
        require_class_scope=True,
    ).exists()


def assignment_operational_director_users(assignment, *, include_supervisors=True) -> list[User]:
    """Return DC/SuperDC users that can open the assignment operational link."""

    enrollment = getattr(assignment, "enrollment", None)
    school_year = getattr(enrollment, "school_year", None)
    course = getattr(enrollment, "course", None)
    if not assignment or not enrollment or not school_year or not course:
        return []
    if getattr(school_year, "status", None) != "active":
        return []

    group_course_scope = OperationalGroupCourse.objects.filter(
        course=course,
        group__is_active=True,
    )
    class_filter = Q(class_group_id=getattr(enrollment, "class_group_ref_id", None))
    class_group_code = (getattr(enrollment, "class_group", "") or "").strip()
    if class_group_code:
        class_filter |= Q(class_group__code=class_group_code)

    director_ids = set(
        OperationalGroupCourseDirectorAssignment.objects.filter(
            group_course__in=group_course_scope,
            curricular_year__value=getattr(enrollment, "curricular_year", None),
            class_group__school_year=school_year,
            is_active=True,
            status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
            curricular_year__is_active=True,
            group_course__group__memberships__user_id=F("director_id"),
            group_course__group__memberships__role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
        )
        .filter(class_filter)
        .values_list("director_id", flat=True)
    )
    recipient_ids = set(director_ids)
    if include_supervisors:
        recipient_ids.update(
            OperationalGroupMembership.objects.filter(
                group_id__in=group_course_scope.values("group_id"),
                role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
                user__role="super_director",
                user__is_active=True,
            ).values_list("user_id", flat=True)
        )
    users = list(User.objects.filter(id__in=recipient_ids, is_active=True).distinct())
    return [user for user in users if user_has_current_operational_assignment_scope(user, assignment)]


DIRECTOR_ASSIGNMENT_ACTIONABLE_TYPES = set(ASSIGNMENT_OPERATIONAL_TYPES).union(
    {
        NotificationType.PROPOSAL_ACCEPTED,
        NotificationType.PROPOSAL_DECLINED,
        NotificationType.ASSIGNMENT_CANCELLED,
        NotificationType.ASSIGNMENT_CLOSED_EARLY,
        NotificationType.ASSIGNMENT_COMPLETED,
        NotificationType.ASSIGNMENT_INTERRUPTION_REQUESTED,
        NotificationType.COMPANY_EVALUATION_SUBMITTED,
        NotificationType.ASSIGNMENT_NEEDS_REASSIGNMENT,
        NotificationType.TUTOR_DEACTIVATED_FALLBACK,
        NotificationType.ASSIGNMENT_ORPHANED,
        NotificationType.FINAL_EVALUATION_SUBMITTED_BY_TUTOR,
    }
)


def _notification_assignment_id(notification) -> str | None:
    metadata = notification.metadata or {}
    raw = metadata.get("assignment_id")
    if raw in (None, ""):
        return None
    return str(raw)


def _is_director_assignment_actionable_notification(notification) -> bool:
    metadata = notification.metadata or {}
    delivery = (metadata.get("notification_delivery") or "").strip().lower()
    if delivery in {"fyi", "historical"}:
        return False
    if notification.type in DIRECTOR_ASSIGNMENT_ACTIONABLE_TYPES:
        return True
    link = notification.link or ""
    return link.startswith("/director/assignments/") or link.startswith("/super-director/assignments/")


def invalid_current_actionable_notification_ids_for_user(user) -> list[int]:
    """Unread operational tasks that no longer match the user's current scope.

    These notifications remain available in the historical inbox when read or
    when the caller asks for all notifications, but they must not drive task
    counters or the unread dropdown.
    """

    if getattr(user, "role", None) not in {"director", "course_director", "super_director"}:
        return []
    from internships.models import InternshipAssignment

    stale_ids: list[int] = []
    notes = list(Notification.objects.filter(
        recipient=user,
        is_read=False,
        deleted_at__isnull=True,
        type__in=DIRECTOR_ASSIGNMENT_ACTIONABLE_TYPES,
    ).only("id", "type", "link", "metadata"))
    assignment_ids = {
        assignment_id
        for note in notes
        if _is_director_assignment_actionable_notification(note)
        for assignment_id in [_notification_assignment_id(note)]
        if assignment_id is not None
    }
    assignments = {
        str(item.id): item
        for item in InternshipAssignment.objects.filter(id__in=assignment_ids)
        .select_related("enrollment", "enrollment__school_year", "enrollment__course")
    }

    if getattr(user, "role", None) == "super_director":
        stale_supervisor_ids = []
        for note in notes:
            if not _is_director_assignment_actionable_notification(note):
                continue
            assignment = assignments.get(_notification_assignment_id(note))
            enrollment = getattr(assignment, "enrollment", None)
            school_year = getattr(enrollment, "school_year", None)
            if assignment is None or getattr(school_year, "status", None) != "active":
                stale_supervisor_ids.append(note.id)
        return stale_supervisor_ids

    valid_assignment_ids: set[str] = set()
    assignments_by_year: dict[str, list[str]] = {}
    for assignment_id, assignment in assignments.items():
        enrollment = getattr(assignment, "enrollment", None)
        school_year = getattr(enrollment, "school_year", None)
        if not enrollment or not school_year or getattr(school_year, "status", None) != "active":
            continue
        assignments_by_year.setdefault(getattr(school_year, "code", ""), []).append(assignment_id)

    from users.models import StudentEnrollment

    for school_year_code, year_assignment_ids in assignments_by_year.items():
        scope_entries = get_course_scope_entries_for_context(
            user,
            DIRECTOR_CONTEXT,
            school_year=school_year_code,
        )
        if scope_entries is None:
            valid_assignment_ids.update(year_assignment_ids)
            continue
        if not scope_entries:
            continue
        enrollment_ids = [
            getattr(assignments[assignment_id], "enrollment_id", None)
            for assignment_id in year_assignment_ids
        ]
        valid_enrollment_ids = set(
            filter_queryset_by_course_scope_entries(
                StudentEnrollment.objects.filter(pk__in=enrollment_ids),
                scope_entries,
                course_field="course_id",
                curricular_year_field="curricular_year",
                class_group_ref_field="class_group_ref_id",
                class_group_field="class_group",
                require_class_scope=True,
            ).values_list("id", flat=True)
        )
        valid_assignment_ids.update(
            assignment_id
            for assignment_id in year_assignment_ids
            if getattr(assignments[assignment_id], "enrollment_id", None) in valid_enrollment_ids
        )

    for note in notes:
        if not _is_director_assignment_actionable_notification(note):
            continue
        assignment_id = _notification_assignment_id(note)
        if assignment_id is None:
            continue
        if assignment_id not in valid_assignment_ids:
            stale_ids.append(note.id)
    return stale_ids


def create_notifications(
    *,
    recipients: Iterable[Optional[User]],
    notification_type: str,
    title: str,
    message: str,
    link: str = "",
    email_subject: str = "",
    actor=None,
    send_email: bool = True,
    dedupe_unread: bool = False,
    metadata: Optional[dict] = None,
    dedupe_key_fields: Optional[Sequence[str]] = None,
):
    recipient_list = []
    for user in recipients:
        if not user or not getattr(user, "id", None):
            continue
        if actor and getattr(actor, "id", None) == user.id:
            continue
        recipient_list.append(user)
    deduped = list({user.id: user for user in recipient_list}.values())
    created = []
    with transaction.atomic():
        for user in deduped:
            notification, was_created = create_notification_once(
                recipient=user,
                notification_type=notification_type,
                title=title,
                message=message,
                link=link,
                dedupe_unread=dedupe_unread,
                metadata=metadata,
                dedupe_key_fields=dedupe_key_fields,
            )
            if was_created:
                created.append(notification)
    if send_email and created:
        subject = email_subject or title
        created_recipient_ids = {notification.recipient_id for notification in created}
        for user in deduped:
            if user.id not in created_recipient_ids:
                continue
            email = (getattr(user, "email", "") or "").strip()
            if not email:
                continue
            try:
                send_transactional_email(
                    to_email=email,
                    subject=subject,
                    template_name_html="emails/generic_notification.html",
                    template_name_txt="emails/generic_notification.txt",
                    context={
                        "title": title,
                        "message": message,
                        "link": frontend_join(link) if link else "",
                        "recipient_name": (user.get_full_name() or "").strip() or user.email,
                    },
                )
            except Exception:
                logger.warning(
                    "Failed to send notification email recipient_id=%s type=%s link=%s",
                    user.id,
                    notification_type,
                    link,
                    exc_info=True,
                )
    return created


def create_notification_once(
    *,
    recipient: User,
    notification_type: str,
    title: str,
    message: str,
    link: str = "",
    dedupe_unread: bool = True,
    metadata: Optional[dict] = None,
    dedupe_key_fields: Optional[Sequence[str]] = None,
) -> tuple[Notification, bool]:
    normalized_link = link or ""
    normalized_metadata = metadata or {}
    if dedupe_unread:
        candidates = Notification.objects.filter(
            recipient=recipient,
            type=notification_type,
            link=normalized_link,
            is_read=False,
            deleted_at__isnull=True,
        ).order_by("-created_at", "-id")
        if dedupe_key_fields:
            dedupe_fields = tuple(dedupe_key_fields)
            candidates = [
                candidate
                for candidate in candidates
                if _metadata_matches(candidate.metadata, normalized_metadata, dedupe_fields)
            ]
            notification = candidates[0] if candidates else None
        else:
            notification = candidates.first()
        if notification:
            update_fields = []
            if notification.title != title:
                notification.title = title
                update_fields.append("title")
            if notification.message != message:
                notification.message = message
                update_fields.append("message")
            if notification.metadata != normalized_metadata:
                notification.metadata = normalized_metadata
                update_fields.append("metadata")
            if update_fields:
                notification.updated_at = timezone.now()
                update_fields.append("updated_at")
                notification.save(update_fields=update_fields)
            return notification, False
    return (
        Notification.objects.create(
            recipient=recipient,
            type=notification_type,
            title=title,
            message=message,
            link=normalized_link,
            metadata=normalized_metadata,
        ),
        True,
    )


def _metadata_matches(source: Optional[dict], expected: Optional[dict], fields: Sequence[str]) -> bool:
    source = source or {}
    expected = expected or {}
    return all(field in source and field in expected and source.get(field) == expected.get(field) for field in fields)


def mark_unread_notifications_read(
    *,
    recipients: Iterable[Optional[User]],
    notification_type: str,
    link: str = "",
    metadata: Optional[dict] = None,
) -> int:
    recipient_ids = {
        user.id
        for user in recipients
        if user is not None and getattr(user, "id", None)
    }
    if not recipient_ids:
        return 0
    now = timezone.now()
    queryset = Notification.objects.filter(
        recipient_id__in=recipient_ids,
        type=notification_type,
        link=link or "",
        is_read=False,
        deleted_at__isnull=True,
    )
    if metadata:
        fields = tuple(metadata.keys())
        matching_ids = [
            notification.id
            for notification in queryset.only("id", "metadata")
            if _metadata_matches(notification.metadata, metadata, fields)
        ]
        if not matching_ids:
            return 0
        queryset = Notification.objects.filter(id__in=matching_ids)
    return queryset.update(is_read=True, read_at=now, updated_at=now)


def mark_notification_read(notification: Notification):
    if notification.is_read:
        return notification
    now = timezone.now()
    notification.is_read = True
    notification.read_at = now
    notification.updated_at = now
    notification.save(update_fields=["is_read", "read_at", "updated_at"])
    return notification


def soft_delete_notification(notification: Notification):
    if notification.deleted_at:
        return notification
    now = timezone.now()
    notification.deleted_at = now
    notification.updated_at = now
    notification.save(update_fields=["deleted_at", "updated_at"])
    return notification
