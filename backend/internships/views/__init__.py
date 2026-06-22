import csv
import json
import logging
import os
import zipfile
from io import BytesIO, StringIO

from django.db import transaction
from datetime import timedelta
from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import BooleanField, Count, DateTimeField, Exists, F, OuterRef, Prefetch, Q, Subquery, Sum, Value
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.text import get_valid_filename
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.views import APIView
from rest_framework.decorators import action
from rest_framework.exceptions import MethodNotAllowed, PermissionDenied, ValidationError, APIException
from rest_framework.parsers import JSONParser, MultiPartParser, FormParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.throttling import ScopedRateThrottle
from django.contrib.auth import get_user_model
from rest_framework.response import Response

from core import audit as domain_audit
from core.institution import get_platform_name
from core.policies import can_manage_assignment_tutor, is_company as policy_is_company
from core.utils.frontend_urls import frontend_join
from users.models import CompanyAccessActivationToken, CompanyCourseAssociationRequest, CompanyLocation, CompanyProfile, CompanyCourse, CompanyCourseScope, CompanySchoolYearActivation, CompanyTutor, Course, OperationalGroupMembership, SchoolYear, StudentEnrollment, StudentProfile
from users.permissions import IsApprovedCompany, IsOperationallyActiveCompany, IsSuperDirector
from users import policies as user_policies
from users.services.company_course_scopes import (
    company_course_allowed,
    filter_companies_for_director_visibility,
    get_company_course_entries,
    resolve_company_scope_school_year,
    write_company_course_scopes,
)
from users.services.company_school_year_activation import (
    activate_company_for_school_year,
    deactivate_company_for_school_year,
    get_company_school_year_activation_payload,
    ensure_company_operational_activation,
    notify_company_school_year_activation,
)
from users.services.acting_context import (
    ACTING_CONTEXT_HEADER,
    DIRECTOR_CONTEXT,
    SUPER_DIRECTOR_CONTEXT,
    get_allowed_acting_contexts,
    get_request_acting_context,
    normalize_acting_context,
)
from users.utils.course_scopes import (
    filter_queryset_by_course_scope_entries,
    get_course_scope_entries_for_context,
    get_director_course_ids,
    get_technician_course_ids,
)
from users.utils.school_years import (
    ActiveSchoolYearResolutionError,
    apply_school_year_scope,
    get_active_school_year,
    get_effective_school_year,
    resolve_effective_school_year,
)
from users.utils.notifications import (
    COMPANY_APPROVED_ACCOUNT,
    COMPANY_ONBOARDING_SUBMITTED_TO_DC,
    COMPANY_REJECTED_ACCOUNT,
    dispatch_notification,
)
from users.emails.service import send_transactional_email
from users.services.notifications import (
    assignment_operational_director_users,
    course_manager_users,
    create_notifications,
    mark_unread_notifications_read,
)
from users.services import notification_identities
from users.services.profile_completeness import get_missing_fields
from users.services.enrollments import (
    get_or_create_enrollment_for_student_year,
    normalize_school_year_code,
    resolve_student_academic_context,
)

from ..models import (
    AssignmentDocument,
    DocumentTemplate,
    FinalPlanningRevision,
    InternshipOffer,
    InternshipPlacement,
    Internship,
    InternshipAssignment,
    InternshipFollowUpRecord,
    CandidateApplication,
    DailyLogEntryReopenHistory,
    InternshipDailyLog,
    InternshipDailyLogEntry,
    InternshipDailyLogEvidence,
    InternshipDailySummaryReport,
    InternshipExpectedDayExceptionAttachment,
    InternshipExpectedDayException,
    InternshipExpectedLogDay,
    InternshipFinalEvaluation,
    TimesheetEntry,
    CourseYearRequirement,
)
from ..permissions import (
    CanManageAssignments,
    CanManageDailyLogs,
    CanManageDocumentTemplates,
    CanManageStudents,
    IsCompanyUser,
    IsDirectorOrAdmin,
    IsStudentUser,
    ReadOnly,
)
from ..policies import CourseScopedQuerysetMixin, require_student_in_scope
from ..serializers import (
    COMPANY_STATUS_OUT,
    DirectorManagedCompanyCreateSerializer,
    DocumentTemplateSerializer,
    CompanyProfileReviewSerializer,
    CompanyProfileSerializer,
    InternshipOfferReviewSerializer,
    InternshipOfferSerializer,
    InternshipPlacementSerializer,
    InternshipPlacementUpdateSerializer,
    InternshipSerializer,
    InternshipCreateUpdateSerializer,
    SchoolManagedAssignmentCreateSerializer,
    SchoolInternshipAssignStudentSerializer,
    SchoolInternshipOpportunityUpdateSerializer,
    InternshipReviewSerializer,
    InternshipAssignSerializer,
    AssignmentWriteSerializer,
    AssignmentDocumentCreateSerializer,
    AssignmentDocumentListSerializer,
    AssignmentDocumentPatchSerializer,
    InternshipFollowUpRecordSerializer,
    AssignmentSerializer,
    AssignmentActionSerializer,
    AssignmentCloseEarlySerializer,
    AssignmentStatusUpdateSerializer,
    CandidateApplicationSerializer,
    CandidateApplicationCreateSerializer,
    CandidateApplicationStatusSerializer,
    InternshipFinalizeSerializer,
    CompanyInternshipListSerializer,
    CompanyInternshipDetailSerializer,
    CompanyAssignmentEvaluationSerializer,
    CompanyFinalEvaluationSerializer,
    CompanyFinalEvaluationSubmitSerializer,
    CompanyFinalEvaluationUpsertSerializer,
    StudentFinalEvaluationSerializer,
    CompanyAssignmentInterruptionRequestSerializer,
    CompanyDailyLogEntryReadSerializer,
    DirectorAssignmentOperationalDetailSerializer,
    DirectorDailyLogEntryDetailSerializer,
    DirectorDailyLogEntryListSerializer,
    DailyLogAttendanceConfirmSerializer,
    DirectorDailyLogBulkReviewSerializer,
    DirectorDailyLogReopenSerializer,
    DirectorDailyLogReviewSerializer,
    DirectorFinalEvaluationValidateSerializer,
    DailyLogEvidenceSerializer,
    DailyLogEvidenceUploadSerializer,
    DailyLogEntryWriteSerializer,
    DailyLogMeSerializer,
    DirectorExpectedDayExceptionListSerializer,
    DirectorExpectedDayExceptionReviewSerializer,
    DirectorExpectedDayExceptionSerializer,
    StudentExpectedDayExceptionAttachmentSerializer,
    StudentExpectedDayExceptionAttachmentUploadSerializer,
    StudentExpectedDayExceptionSerializer,
    StudentExpectedDayExceptionUpsertSerializer,
    StudentDailySummaryReportSerializer,
    DirectorDailySummaryReportListSerializer,
    DailySummaryReportReviewSerializer,
    TimesheetEntrySerializer,
    TimesheetSubmitSerializer,
    TimesheetReviewSerializer,
    TimesheetOverrideSerializer,
    CourseYearRequirementSerializer,
)
from ..utils.academic_year import infer_academic_year
from ..services.expected_days import generate_expected_days_for_internship_assignments
from ..services.expected_day_reconciliation import (
    count_missing_expected_days,
    reconcile_expected_days_for_assignment,
)
from ..services.progress_metrics import (
    assignment_progress_annotation_expressions,
    assignment_progress_snapshot,
    assignment_required_minutes,
    daily_log_progress_totals_by_year,
)
from ..services.planning import (
    build_final_planning_signature,
    build_final_planning_snapshot,
    internship_has_real_daily_log_execution,
)
from ..services.daily_summary_reports import (
    get_or_build_daily_summary_report,
    get_or_create_daily_summary_report,
    review_daily_summary_report,
    submit_daily_summary_report,
)
from ..services.final_daily_log_maps import (
    final_daily_log_map_pdf_filename,
    get_or_create_assignment_final_daily_log_map_document,
)
from ..services.final_evaluation_pdfs import (
    build_final_evaluation_pdf,
    final_evaluation_pdf_filename,
)
from ..services.expected_day_exceptions import create_or_update_expected_day_exception
from ..services.expected_day_exception_attachments import add_exception_attachment
from ..services.expected_day_exception_reviews import review_expected_day_exception
from ..services.final_evaluations import (
    submit_company_final_evaluation,
    upsert_company_final_evaluation,
    validate_director_final_evaluation,
)
from ..services.assignment_completion_checklist import (
    COMPLETION_BLOCKED_MESSAGE,
    DOCUMENTS_COMPLETION_BLOCKED_MESSAGE,
    build_assignment_completion_checklist,
    get_completion_checklist_blocking_items,
)
from ..services.assignment_closure import ensure_assignment_not_closed
from ..services.assignment_documents import update_assignment_document
from ..services.assignment_notifications import sync_assignment_notifications
from ..services.assignment_lifecycle import transition_assignment_status
from ..services.operational_responsibility import (
    assign_tutor as assign_assignment_tutor,
    deactivate_tutor_fallback,
    notify_assignment_needs_reassignment,
    remove_tutor as remove_assignment_tutor,
    sync_assignment_operational_state,
)
from ..services.assignment_retention import apply_assignment_retention_expiry
from ..services.school_managed_assignments import (
    assign_student_to_school_internship,
    create_school_internship_opportunity,
    create_school_managed_assignment,
    update_school_internship_opportunity,
)
from users.company_management import CompanyLocationSerializer, CompanyTutorReadSerializer, CompanyTutorUpdateSerializer
from users.services.notification_targets import (
    company_assignment_url,
    director_assignment_url,
    director_offer_review_url,
    student_assignments_url,
    student_daily_log_url,
    super_director_applications_url,
    super_director_assignment_url,
)
from users.services.notification_types import NotificationType


def _expected_days_with_exception_queryset():
    return (
        InternshipExpectedLogDay.objects.select_related("entry", "exception")
        .prefetch_related("entry__evidence_files")
        .annotate(
            has_exception_attachments=Exists(
                InternshipExpectedDayExceptionAttachment.objects.filter(
                    exception_id=OuterRef("exception__pk")
                )
            )
        )
        .order_by("expected_date", "id")
    )


class ConflictError(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "Conflict."
    default_code = "conflict"


logger = logging.getLogger(__name__)


def _normalize_validation_scalar(key, value):
    if isinstance(value, (list, tuple)) and len(value) == 1:
        value = value[0]
    if key.endswith("_count"):
        try:
            return int(value)
        except (TypeError, ValueError):
            return value
    return value


def _validation_error_payload(exc):
    detail = getattr(exc, "detail", exc)
    if isinstance(detail, dict):
        payload = {}
        for key, value in detail.items():
            payload[key] = _normalize_validation_scalar(key, value)
        if "detail" in payload:
            return payload
        non_field_errors = payload.get("non_field_errors")
        if isinstance(non_field_errors, dict):
            nested = dict(non_field_errors)
            if "detail" in nested:
                return nested
        if isinstance(non_field_errors, (list, tuple)) and non_field_errors:
            first = non_field_errors[0]
            if isinstance(first, dict):
                nested = dict(first)
                if "detail" in nested:
                    return nested
            return {"detail": str(first)}
        return {"detail": str(payload), **payload}
    if isinstance(detail, (list, tuple)) and detail:
        return {"detail": str(detail[0])}
    return {"detail": str(detail)}


from core.utils.csv_export import (  # noqa: E402
    csv_response as _csv_response,
    is_csv_export as _is_csv_export,
)


def _classify_assignment_progress(queryset, *, school_year_code):
    low_ids = []
    near_ids = []
    payload_by_id = {}
    assignments = queryset.annotate(
        **assignment_progress_annotation_expressions(school_year_code=school_year_code)
    ).filter(
        status=InternshipAssignment.STATUS_ACCEPTED
    )
    for assignment in assignments:
        approved_minutes = int(getattr(assignment, "approved_minutes_progress", 0) or 0)
        required_minutes = int(assignment.internship.required_total_minutes or 0) or int(
            getattr(assignment.enrollment, "required_total_minutes", 0) or 0
        )
        if required_minutes <= 0:
            continue
        ratio = approved_minutes / required_minutes
        payload_by_id[assignment.id] = {
            "approved_minutes": approved_minutes,
            "required_minutes": required_minutes,
            "progress_ratio": round(ratio, 4),
        }
        if ratio < 0.25:
            low_ids.append(assignment.id)
        elif ratio < 1 and ratio >= 0.8:
            near_ids.append(assignment.id)
    return {"low_ids": low_ids, "near_ids": near_ids, "payload_by_id": payload_by_id}


def _company_label(company):
    if not company:
        return ""
    return (
        getattr(company, "trade_name", "")
        or getattr(company, "legal_name", "")
        or getattr(company, "nome_empresa", "")
        or getattr(company, "company_email", "")
    )


def _student_label(user):
    if not user:
        return "Aluno"
    full_name = (user.get_full_name() or "").strip()
    return full_name or user.email or "Aluno"


def _require_director_operational_context(request):
    from users.services.director_state import resolve_director_operational_state

    user = request.user
    acting_context = get_request_acting_context(request, user)
    if getattr(user, "role", None) not in {"director", "course_director", "super_director"}:
        raise PermissionDenied("Acesso reservado a direção de curso em contexto operacional.")
    if acting_context not in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}:
        raise PermissionDenied("Selecione um contexto operacional válido para consultar o diário de estágio.")
    if acting_context == DIRECTOR_CONTEXT:
        state = resolve_director_operational_state(user)
        if not state or not state.get("can_manage_daily_logs"):
            # Returning empty data is preferable to a 403 here so the frontend
            # can render a contextual waiting message based on the
            # ``director_operational_state`` exposed via /api/me/.
            return acting_context
    return acting_context


def _director_daily_log_entries_queryset(request, *, is_object_request=False):
    acting_context = _require_director_operational_context(request)
    effective_year = get_effective_school_year(request).code
    scope_entries = get_course_scope_entries_for_context(
        request.user,
        acting_context,
        school_year=effective_year,
    )
    if scope_entries is not None and not scope_entries:
        return InternshipDailyLogEntry.objects.none()

    qs = InternshipDailyLogEntry.objects.select_related(
        "daily_log",
        "daily_log__student",
        "daily_log__company",
        "daily_log__assignment",
        "assignment",
        "assignment__internship",
        "assignment__internship__company",
        "assignment__internship__course",
        "assignment__enrollment",
        "assignment__enrollment__school_year",
        "reviewed_by",
    )

    if effective_year:
        qs = qs.filter(assignment__enrollment__school_year__code=effective_year)

    qs = filter_queryset_by_course_scope_entries(
        qs,
        scope_entries,
        course_field="assignment__enrollment__course_id",
        curricular_year_field="assignment__enrollment__curricular_year",
        class_group_ref_field="assignment__enrollment__class_group_ref_id",
        class_group_field="assignment__enrollment__class_group",
        require_class_scope=(acting_context == DIRECTOR_CONTEXT),
    )

    return qs.annotate(evidence_count=Count("evidence_files", distinct=True))


def _director_daily_log_assignments_queryset(request, *, is_object_request=False):
    acting_context = _require_director_operational_context(request)
    effective_year = get_effective_school_year(request).code
    scope_entries = get_course_scope_entries_for_context(
        request.user,
        acting_context,
        school_year=effective_year,
    )
    if scope_entries is not None and not scope_entries:
        return InternshipAssignment.objects.none()

    qs = InternshipAssignment.objects.select_related(
        "internship",
        "internship__company",
        "internship__course",
        "enrollment",
        "enrollment__student_profile__user",
        "enrollment__school_year",
        "final_evaluation",
    )

    if effective_year:
        qs = qs.filter(enrollment__school_year__code=effective_year)

    return filter_queryset_by_course_scope_entries(
        qs,
        scope_entries,
        course_field="enrollment__course_id",
        curricular_year_field="enrollment__curricular_year",
        class_group_ref_field="enrollment__class_group_ref_id",
        class_group_field="enrollment__class_group",
        require_class_scope=(acting_context == DIRECTOR_CONTEXT),
    )


def _assignment_documents_visible_assignments_queryset(request):
    user = request.user
    if not user or not user.is_authenticated:
        return InternshipAssignment.objects.none()

    if user.is_staff:
        qs = InternshipAssignment.objects.select_related(
            "internship",
            "internship__company",
            "internship__course",
            "enrollment",
            "enrollment__student_profile__user",
            "enrollment__school_year",
        )
        effective_year = get_effective_school_year(request).code
        if effective_year:
            qs = qs.filter(enrollment__school_year__code=effective_year)
        return qs

    if getattr(user, "role", None) == "student":
        return InternshipAssignment.objects.select_related(
            "internship",
            "internship__company",
            "internship__course",
            "enrollment",
            "enrollment__student_profile__user",
            "enrollment__school_year",
        ).filter(enrollment__student_profile__user=user)

    return _director_daily_log_assignments_queryset(request)


def _follow_up_visible_assignments_queryset(request):
    user = request.user
    if not user or not user.is_authenticated:
        return InternshipAssignment.objects.none()

    base = InternshipAssignment.objects.select_related(
        "internship",
        "internship__company",
        "internship__course",
        "enrollment",
        "enrollment__student_profile__user",
        "enrollment__school_year",
        "company_tutor",
    )

    if user.is_staff:
        effective_year = get_effective_school_year(request).code
        return base.filter(enrollment__school_year__code=effective_year) if effective_year else base

    acting_context = get_request_acting_context(request, user)
    if acting_context in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}:
        return _director_daily_log_assignments_queryset(request)

    if getattr(user, "role", None) == "student":
        return base.filter(enrollment__student_profile__user=user)

    if getattr(user, "role", None) == "company":
        profile = getattr(user, "company_profile", None)
        return base.filter(internship__company=profile) if profile else base.none()

    if getattr(user, "role", None) == "company_tutor":
        return base.filter(
            company_tutor=user,
            internship__company__uses_tutors=True,
            company_tutor__company_tutor__is_active=True,
            company_tutor__company_tutor__company_id=F("internship__company_id"),
        )

    return base.none()


def _follow_up_records_queryset_for_request(request):
    user = request.user
    assignments_qs = _follow_up_visible_assignments_queryset(request)
    qs = InternshipFollowUpRecord.objects.select_related(
        "assignment",
        "assignment__internship",
        "assignment__internship__company",
        "assignment__enrollment__school_year",
        "assignment__enrollment__student_profile__user",
        "created_by",
    ).filter(assignment__in=assignments_qs)

    if not user or not user.is_authenticated:
        return qs.none()
    acting_context = get_request_acting_context(request, user)
    if user.is_staff or acting_context in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}:
        include_archived = (request.query_params.get("include_archived") or "").strip().lower()
        if include_archived not in {"1", "true", "yes"}:
            qs = qs.filter(archived_at__isnull=True)
        return qs
    qs = qs.filter(archived_at__isnull=True)
    if getattr(user, "role", None) == "student":
        return qs.filter(
            visibility__in=[
                InternshipFollowUpRecord.VISIBILITY_SHARED_STUDENT,
                InternshipFollowUpRecord.VISIBILITY_SHARED_ALL,
            ]
        )
    if getattr(user, "role", None) in {"company", "company_tutor"}:
        return qs.filter(
            visibility__in=[
                InternshipFollowUpRecord.VISIBILITY_SHARED_COMPANY,
                InternshipFollowUpRecord.VISIBILITY_SHARED_ALL,
            ]
        )
    return qs.none()


def _require_follow_up_write_access(request):
    user = request.user
    if not user or not user.is_authenticated:
        raise PermissionDenied("Autenticação obrigatória.")
    if user.is_staff:
        return
    acting_context = get_request_acting_context(request, user)
    if acting_context not in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}:
        raise PermissionDenied("Apenas direção de curso pode gerir registos de acompanhamento.")


def _assignment_overview_item(assignment):
    student_user = getattr(getattr(getattr(assignment, "enrollment", None), "student_profile", None), "user", None)
    internship = getattr(assignment, "internship", None)
    company = getattr(internship, "company", None)
    course = getattr(getattr(assignment, "enrollment", None), "course", None) or getattr(internship, "course", None)
    return {
        "id": str(assignment.id),
        "status": assignment.status,
        "student_name": _student_label(student_user),
        "student_email": getattr(student_user, "email", ""),
        "company": _company_label(company),
        "internship_title": getattr(internship, "title", ""),
        "course": getattr(course, "name", "") or getattr(course, "code", ""),
        "link": f"/director/assignments/{assignment.id}",
    }


DIRECTOR_ASSIGNMENT_OVERVIEW_RECENT_LIMIT = 10


def _assignment_overview_recent_date(assignment):
    return (
        getattr(assignment, "closed_early_at", None)
        or getattr(assignment, "responded_at", None)
        or getattr(assignment, "proposed_at", None)
    )


class DirectorAssignmentOverviewView(APIView):
    permission_classes = [IsAuthenticated, IsDirectorOrAdmin]

    def get(self, request, *args, **kwargs):
        queryset = (
            _director_daily_log_assignments_queryset(request)
            .select_related(
                "internship",
                "internship__company",
                "internship__course",
                "enrollment",
                "enrollment__course",
                "enrollment__student_profile__user",
                "final_evaluation",
            )
            .filter(
                status__in=[
                    InternshipAssignment.STATUS_ACCEPTED,
                    InternshipAssignment.STATUS_COMPLETED,
                    InternshipAssignment.STATUS_CLOSED_EARLY,
                ]
            )
            .order_by("-responded_at", "-proposed_at", "id")
        )
        groups = {
            "ready_to_complete": [],
            "missing_logs": [],
            "pending_exceptions": [],
            "missing_documents": [],
            "pending_evaluation": [],
            "recently_completed": [],
        }
        recently_completed = []

        for assignment in queryset:
            item = _assignment_overview_item(assignment)
            if assignment.status in {
                InternshipAssignment.STATUS_COMPLETED,
                InternshipAssignment.STATUS_CLOSED_EARLY,
            }:
                recently_completed.append((assignment, item))

            if assignment.status == InternshipAssignment.STATUS_ACCEPTED:
                checklist = build_assignment_completion_checklist(assignment)
                checklist_by_key = {entry["key"]: entry for entry in checklist["items"]}

                if checklist["can_complete_now"]:
                    groups["ready_to_complete"].append(item)
                if checklist_by_key.get("daily_logs", {}).get("blocking"):
                    groups["missing_logs"].append(item)
                if checklist_by_key.get("exceptions", {}).get("blocking"):
                    groups["pending_exceptions"].append(item)
                if checklist_by_key.get("documents", {}).get("blocking"):
                    groups["missing_documents"].append(item)

            evaluation = getattr(assignment, "final_evaluation", None)
            if (
                assignment.status in {
                    InternshipAssignment.STATUS_COMPLETED,
                    InternshipAssignment.STATUS_CLOSED_EARLY,
                }
                and (evaluation is None or evaluation.status != InternshipFinalEvaluation.STATUS_FINALIZED)
            ):
                groups["pending_evaluation"].append(item)

        groups["recently_completed"] = [
            item
            for _, item in sorted(
                recently_completed,
                key=lambda pair: _assignment_overview_recent_date(pair[0]),
                reverse=True,
            )[:DIRECTOR_ASSIGNMENT_OVERVIEW_RECENT_LIMIT]
        ]
        return Response(groups)


def _final_daily_log_map_visible_assignments_queryset(request):
    user = request.user
    if not user or not user.is_authenticated:
        return InternshipAssignment.objects.none()

    if user.is_staff:
        return _assignment_documents_visible_assignments_queryset(request)

    if getattr(user, "role", None) in {"director", "course_director", "super_director"}:
        return _director_daily_log_assignments_queryset(request)

    if getattr(user, "role", None) == "company":
        profile = getattr(user, "company_profile", None)
        if not profile:
            return InternshipAssignment.objects.none()
        qs = InternshipAssignment.objects.select_related(
            "internship",
            "internship__company",
            "internship__course",
            "enrollment",
            "enrollment__student_profile__user",
            "enrollment__school_year",
        ).filter(internship__company=profile)
        return apply_school_year_scope(qs, "enrollment__school_year", request)

    if getattr(user, "role", None) == "student":
        return InternshipAssignment.objects.select_related(
            "internship",
            "internship__company",
            "internship__course",
            "enrollment",
            "enrollment__student_profile__user",
            "enrollment__school_year",
        ).filter(enrollment__student_profile__user=user)

    return InternshipAssignment.objects.none()


def _final_package_visible_assignments_queryset(request):
    user = request.user
    if not user or not user.is_authenticated:
        return InternshipAssignment.objects.none()

    if getattr(user, "role", None) == "student":
        return InternshipAssignment.objects.select_related(
            "internship",
            "internship__company",
            "internship__course",
            "enrollment",
            "enrollment__course",
            "enrollment__student_profile__user",
            "enrollment__school_year",
            "daily_log",
        ).filter(enrollment__student_profile__user=user)

    if getattr(user, "role", None) in {"director", "course_director", "super_director"}:
        return _director_daily_log_assignments_queryset(request).select_related(
            "internship",
            "internship__company",
            "internship__course",
            "enrollment",
            "enrollment__course",
            "enrollment__student_profile__user",
            "enrollment__school_year",
            "daily_log",
        )

    return InternshipAssignment.objects.none()


def _student_final_evaluation_visible_assignments_queryset(request):
    user = request.user
    if not user or not user.is_authenticated:
        return InternshipAssignment.objects.none()

    if getattr(user, "role", None) == "student":
        return InternshipAssignment.objects.select_related(
            "internship",
            "internship__company",
            "internship__course",
            "enrollment",
            "enrollment__course",
            "enrollment__student_profile__user",
            "enrollment__school_year",
        ).filter(
            enrollment__student_profile__user=user,
            status=InternshipAssignment.STATUS_COMPLETED,
        )

    if getattr(user, "role", None) in {"director", "course_director", "super_director"}:
        return _director_daily_log_assignments_queryset(request).select_related(
            "internship",
            "internship__company",
            "internship__course",
            "enrollment",
            "enrollment__course",
            "enrollment__student_profile__user",
            "enrollment__school_year",
        ).filter(status=InternshipAssignment.STATUS_COMPLETED)

    return InternshipAssignment.objects.none()


def _require_assignment_document_create_access(request):
    user = request.user
    if user.is_staff:
        return

    acting_context = _require_director_operational_context(request)
    if acting_context != DIRECTOR_CONTEXT:
        raise PermissionDenied("Only directors can upload assignment documents in this sprint.")


def _require_assignment_document_review_access(request):
    user = request.user
    if user.is_staff:
        return

    _require_director_operational_context(request)


def _notify_application_submitted(application, *, actor):
    internship = application.internship_offer
    enrollment = (
        StudentEnrollment.objects.filter(
            student_profile__user=application.student,
            course=internship.course,
            school_year=application.school_year,
        )
        .only("curricular_year")
        .first()
    )
    recipients = course_manager_users(
        course=internship.course,
        school_year=application.school_year,
        curricular_year=getattr(enrollment, "curricular_year", None),
    )
    directors = [user for user in recipients if getattr(user, "role", None) != "super_director"]
    supervisors = [user for user in recipients if getattr(user, "role", None) == "super_director"]
    message = f"{_student_label(application.student)} manifestou interesse no estágio {internship.title}."
    if directors:
        create_notifications(
            recipients=directors,
            notification_type=NotificationType.PROPOSAL_RECEIVED,
            title="Novo interesse registado",
            message=message,
            link=director_offer_review_url(internship),
            email_subject="Novo interesse registado",
            actor=actor,
        )
    if supervisors:
        create_notifications(
            recipients=supervisors,
            notification_type=NotificationType.PROPOSAL_RECEIVED,
            title="Novo interesse registado",
            message=message,
            link=super_director_applications_url(),
            email_subject="Novo interesse registado",
            actor=actor,
        )


def _notify_application_status(application, *, actor, new_status):
    status_labels = {
        CandidateApplication.STATUS_SHORTLISTED: "O diretor selecionou o teu interesse e enviou uma proposta de estágio.",
        CandidateApplication.STATUS_REJECTED: "O teu interesse não avançou para proposta.",
    }
    title_labels = {
        CandidateApplication.STATUS_SHORTLISTED: "Proposta de estágio enviada",
        CandidateApplication.STATUS_REJECTED: "Interesse não selecionado",
    }
    notification_types = {
        CandidateApplication.STATUS_SHORTLISTED: NotificationType.PROPOSAL_CREATED,
        CandidateApplication.STATUS_REJECTED: NotificationType.PROPOSAL_RECEIVED,
    }
    if new_status not in status_labels:
        return
    create_notifications(
        recipients=[application.student],
        notification_type=notification_types[new_status],
        title=title_labels[new_status],
        message=f"{status_labels[new_status]} Estágio: {application.internship_offer.title}.",
        link=student_assignments_url(),
        email_subject=title_labels[new_status],
        actor=actor,
    )


def _notify_assignment_created(assignment, *, actor):
    create_notifications(
        recipients=[assignment.enrollment.student_profile.user],
        notification_type=NotificationType.PROPOSAL_CREATED,
        title="Proposta de estágio enviada",
        message=f"O diretor enviou uma proposta de estágio para {assignment.internship.title}.",
        link=student_assignments_url(),
        email_subject="Proposta de estágio enviada",
        actor=actor,
    )


def _notify_assignment_status(assignment, *, actor, target_status):
    student = assignment.enrollment.student_profile.user
    managers = assignment_operational_director_users(assignment)
    notification_types = {
        InternshipAssignment.STATUS_ACCEPTED: NotificationType.PROPOSAL_ACCEPTED,
        InternshipAssignment.STATUS_DECLINED: NotificationType.PROPOSAL_DECLINED,
        InternshipAssignment.STATUS_CANCELLED: NotificationType.ASSIGNMENT_CANCELLED,
        InternshipAssignment.STATUS_INTERRUPTED: NotificationType.ASSIGNMENT_CANCELLED,
        InternshipAssignment.STATUS_CLOSED_EARLY: NotificationType.ASSIGNMENT_CLOSED_EARLY,
        InternshipAssignment.STATUS_COMPLETED: NotificationType.ASSIGNMENT_COMPLETED,
    }
    student_messages = {
        InternshipAssignment.STATUS_CANCELLED: ("Atribuição cancelada", f"A atribuição para {assignment.internship.title} foi cancelada."),
        InternshipAssignment.STATUS_INTERRUPTED: ("Estágio interrompido", f"O estágio em {assignment.internship.title} foi interrompido."),
        InternshipAssignment.STATUS_CLOSED_EARLY: ("Estágio encerrado antecipadamente", f"O estágio {assignment.internship.title} foi encerrado antecipadamente."),
        InternshipAssignment.STATUS_COMPLETED: ("Estágio concluído", f"O estágio {assignment.internship.title} foi marcado como concluído."),
    }
    manager_messages = {
        InternshipAssignment.STATUS_ACCEPTED: ("Proposta aceite", f"{_student_label(student)} aceitou a proposta para {assignment.internship.title}."),
        InternshipAssignment.STATUS_DECLINED: ("Proposta recusada", f"{_student_label(student)} recusou a proposta para {assignment.internship.title}."),
        InternshipAssignment.STATUS_CANCELLED: ("Atribuição cancelada", f"A atribuição de {_student_label(student)} para {assignment.internship.title} foi cancelada."),
        InternshipAssignment.STATUS_INTERRUPTED: ("Estágio interrompido", f"O estágio de {_student_label(student)} em {assignment.internship.title} foi interrompido."),
        InternshipAssignment.STATUS_CLOSED_EARLY: ("Estágio encerrado antecipadamente", f"O estágio de {_student_label(student)} em {assignment.internship.title} foi encerrado antecipadamente."),
        InternshipAssignment.STATUS_COMPLETED: ("Estágio concluído", f"O estágio de {_student_label(student)} em {assignment.internship.title} foi concluído."),
    }
    if target_status in student_messages:
        title, message = student_messages[target_status]
        create_notifications(
            recipients=[student],
            notification_type=notification_types[target_status],
            title=title,
            message=message,
            link=student_assignments_url(),
            email_subject=title,
            actor=actor,
        )
    if target_status in manager_messages:
        title, message = manager_messages[target_status]
        directors = [user for user in managers if getattr(user, "role", None) != "super_director"]
        supervisors = [user for user in managers if getattr(user, "role", None) == "super_director"]
        if target_status == InternshipAssignment.STATUS_DECLINED:
            if directors:
                create_notifications(
                    recipients=directors,
                    notification_type=notification_types[target_status],
                    title=title,
                    message=message,
                    link=director_assignment_url(assignment),
                    email_subject=title,
                    actor=actor,
                )
            return
        if directors:
            create_notifications(
                recipients=directors,
                notification_type=notification_types[target_status],
                title=title,
                message=message,
                link=director_assignment_url(assignment),
                email_subject=title,
                actor=actor,
            )
        if supervisors:
            create_notifications(
                recipients=supervisors,
                notification_type=notification_types[target_status],
                title=title,
                message=message,
                link=super_director_assignment_url(assignment),
                email_subject=title,
                actor=actor,
            )
    if target_status == InternshipAssignment.STATUS_COMPLETED:
        _notify_final_evaluation_pending(assignment, actor=actor)


def _complete_assignment_minimally(*, assignment, actor):
    if assignment.status != InternshipAssignment.STATUS_ACCEPTED:
        raise ConflictError("A atribuição só pode ser concluída quando está no estado em curso.")

    checklist, blocking_items = get_completion_checklist_blocking_items(assignment)
    if blocking_items:
        documents_item = next((item for item in blocking_items if item["key"] == "documents"), None)
        fields = {
            "blocking_items": blocking_items,
            "can_complete_now": checklist["can_complete_now"],
        }
        if documents_item is not None:
            fields["document_requirements"] = {
                "missing_required": documents_item.get("missing_required", []),
                "document_status_summary": documents_item.get("document_status_summary", []),
            }
        raise ConflictError(
            {
                "detail": (
                    DOCUMENTS_COMPLETION_BLOCKED_MESSAGE
                    if documents_item is not None
                    else COMPLETION_BLOCKED_MESSAGE
                ),
                **fields,
            }
        )

    assignment.status = InternshipAssignment.STATUS_COMPLETED
    assignment.responded_at = timezone.now()
    apply_assignment_retention_expiry(assignment, save=False)
    assignment.save(update_fields=["status", "responded_at", "retention_expires_at"])

    domain_audit.log(
        "assignment_completed",
        actor=actor,
        entity=assignment,
        metadata={"from_status": InternshipAssignment.STATUS_ACCEPTED, "to_status": InternshipAssignment.STATUS_COMPLETED},
    )

    if assignment.internship.status == Internship.STATUS_ACTIVE:
        remaining_active = InternshipAssignment.objects.filter(
            internship=assignment.internship,
            status=InternshipAssignment.STATUS_ACCEPTED,
        ).exclude(pk=assignment.pk)
        if not remaining_active.exists():
            assignment.internship.mark_completed(actor)
            assignment.internship.save()

    return assignment


def _close_assignment_early(*, assignment, actor, reason):
    if assignment.status not in {
        InternshipAssignment.STATUS_ACCEPTED,
        InternshipAssignment.STATUS_INTERRUPTED,
    }:
        raise ConflictError("A atribuição só pode ser encerrada antecipadamente quando está em curso ou interrompida.")

    previous_status = assignment.status
    now = timezone.now()
    assignment.status = InternshipAssignment.STATUS_CLOSED_EARLY
    assignment.responded_at = now
    assignment.closed_early_at = now
    assignment.closed_early_reason = reason
    apply_assignment_retention_expiry(assignment, save=False)
    assignment.save(update_fields=["status", "responded_at", "closed_early_at", "closed_early_reason", "retention_expires_at"])

    domain_audit.log(
        "assignment_closed_early",
        actor=actor,
        entity=assignment,
        metadata={"from_status": previous_status, "to_status": InternshipAssignment.STATUS_CLOSED_EARLY},
    )

    if assignment.internship.status == Internship.STATUS_ACTIVE:
        remaining_active = InternshipAssignment.objects.filter(
            internship=assignment.internship,
            status=InternshipAssignment.STATUS_ACCEPTED,
        ).exclude(pk=assignment.pk)
        if not remaining_active.exists():
            assignment.internship.mark_completed(actor)
            assignment.internship.save()

    return assignment


def _notify_assignment_interruption_requested(assignment, *, actor):
    student = assignment.enrollment.student_profile.user
    company = getattr(assignment.internship, "company", None)
    company_name = getattr(company, "legal_name", "") or getattr(company, "trade_name", "") or "empresa"
    managers = assignment_operational_director_users(assignment)

    create_notifications(
        recipients=[student],
        notification_type=NotificationType.ASSIGNMENT_INTERRUPTION_REQUESTED,
        title="Pedido de interrupção do estágio",
        message=f"A empresa {company_name} pediu a interrupção do estágio {assignment.internship.title}.",
        link=student_assignments_url(),
        email_subject="Pedido de interrupção do estágio",
        actor=actor,
    )

    directors = [user for user in managers if getattr(user, "role", None) != "super_director"]
    if directors:
        create_notifications(
            recipients=directors,
            notification_type=NotificationType.ASSIGNMENT_INTERRUPTION_REQUESTED,
            title="Pedido de interrupção pendente",
            message=f"A empresa pediu a interrupção do estágio de {_student_label(student)} em {assignment.internship.title}.",
            link=director_assignment_url(assignment),
            email_subject="Pedido de interrupção pendente",
            actor=actor,
        )


def _notify_assignment_interruption_rejected(assignment, *, actor):
    company_user = getattr(getattr(assignment.internship, "company", None), "user", None)
    if not company_user:
        return
    create_notifications(
        recipients=[company_user],
        notification_type=NotificationType.ASSIGNMENT_INTERRUPTION_REJECTED,
        title="Pedido de interrupção recusado",
        message=f"O diretor recusou o pedido de interrupção do estágio {assignment.internship.title}.",
        link=company_assignment_url(assignment),
        email_subject="Pedido de interrupção recusado",
        actor=actor,
    )


def _request_assignment_interruption(*, assignment, actor, reason):
    if assignment.status != InternshipAssignment.STATUS_ACCEPTED:
        raise ValidationError({"status": "Só é possível pedir interrupção para uma atribuição aceite."})
    company = getattr(assignment.internship, "company", None)
    if getattr(company, "user", None) != actor:
        raise PermissionDenied("Só a empresa proprietária pode pedir a interrupção.")

    normalized_reason = (reason or "").strip()
    if not normalized_reason:
        raise ValidationError({"reason": "Indique o motivo do pedido de interrupção."})

    assignment.status = InternshipAssignment.STATUS_INTERRUPTION_REQUESTED
    assignment.responded_at = timezone.now()
    assignment.interruption_requested_at = assignment.responded_at
    assignment.interruption_requested_by = actor
    assignment.interruption_reason = normalized_reason
    assignment.interruption_decided_at = None
    assignment.interruption_decided_by = None
    assignment.interruption_decision_note = ""
    assignment.save(
        update_fields=[
            "status",
            "responded_at",
            "interruption_requested_at",
            "interruption_requested_by",
            "interruption_reason",
            "interruption_decided_at",
            "interruption_decided_by",
            "interruption_decision_note",
        ]
    )
    domain_audit.log(
        "assignment_interruption_requested",
        actor=actor,
        entity=assignment,
        metadata={
            "from_status": InternshipAssignment.STATUS_ACCEPTED,
            "to_status": InternshipAssignment.STATUS_INTERRUPTION_REQUESTED,
        },
    )
    return assignment


def _notify_company_evaluation_submitted(assignment, *, actor):
    student = assignment.enrollment.student_profile.user
    managers = assignment_operational_director_users(assignment)
    message = f"A empresa submeteu a avaliação final de {assignment.internship.title}."
    create_notifications(
        recipients=[student],
        notification_type=NotificationType.COMPANY_EVALUATION_SUBMITTED,
        title="Avaliação final submetida",
        message=message,
        link=student_assignments_url(),
        email_subject="Avaliação final submetida",
        actor=actor,
    )
    directors = [user for user in managers if getattr(user, "role", None) != "super_director"]
    supervisors = [user for user in managers if getattr(user, "role", None) == "super_director"]
    if directors:
        create_notifications(
            recipients=directors,
            notification_type=NotificationType.COMPANY_EVALUATION_SUBMITTED,
            title="Avaliação final submetida",
            message=message,
            link=director_assignment_url(assignment),
            email_subject="Avaliação final submetida",
            actor=actor,
        )
    if supervisors:
        create_notifications(
            recipients=supervisors,
            notification_type=NotificationType.COMPANY_EVALUATION_SUBMITTED,
            title="Avaliação final submetida",
            message=message,
            link=super_director_assignment_url(assignment),
            email_subject="Avaliação final submetida",
            actor=actor,
        )


def _notify_daily_log_rejected(entry, *, actor):
    student = entry.assignment.enrollment.student_profile.user
    identity = notification_identities.daily_log_rejected(entry)
    create_notifications(
        recipients=[student],
        notification_type=NotificationType.DAILY_LOG_REJECTED,
        title="Sumário diário rejeitado",
        message="Um sumário diário foi rejeitado e precisa de correção.",
        link=student_daily_log_url(),
        actor=actor,
        send_email=False,
        dedupe_unread=True,
        metadata=identity.metadata,
        dedupe_key_fields=identity.dedupe_key_fields,
    )


def _notify_daily_log_reopened(entry, *, actor, reason):
    student = entry.assignment.enrollment.student_profile.user
    identity = notification_identities.daily_log_rejected(entry)
    day = entry.entry_date.strftime("%d/%m/%Y") if entry.entry_date else "indicado"
    create_notifications(
        recipients=[student],
        notification_type=NotificationType.DAILY_LOG_REJECTED,
        title="Sumário diário reaberto",
        message=f"O dia {day} foi reaberto pelo Diretor de Curso e precisa de correção. Motivo: {reason}",
        link=student_daily_log_url(),
        actor=actor,
        send_email=False,
        dedupe_unread=True,
        metadata=identity.metadata,
        dedupe_key_fields=identity.dedupe_key_fields,
    )


def _notify_daily_log_divergence_to_directors(entry, *, actor):
    """Notifica o(s) Diretor(es) de Curso quando a empresa/tutor sinaliza uma
    divergência num registo diário. A validação pedagógica é exclusiva do DC,
    por isso a sinalização operacional encaminha o registo de volta para a fila
    de revisão do DC."""
    assignment = entry.assignment
    directors = assignment_operational_director_users(assignment)
    if not directors:
        return
    identity = notification_identities.pending_daily_log_review(assignment)
    create_notifications(
        recipients=directors,
        notification_type=NotificationType.PENDING_DAILY_LOG_REVIEW,
        title="Divergência sinalizada num registo diário",
        message="A empresa/tutor sinalizou uma divergência num registo diário que requer a sua revisão.",
        link=director_assignment_url(assignment),
        actor=actor,
        send_email=False,
        dedupe_unread=True,
        metadata=identity.metadata,
        dedupe_key_fields=identity.dedupe_key_fields,
    )


def _apply_daily_log_attendance(entry, *, actor, attendance, note, actor_role):
    """Apply an operational attendance confirmation (company/tutor) to an entry.

    Attendance is independent from the pedagogical ``status``: it never changes
    the Director's validation. A confirmed absence escalates to the Course
    Director and, via reconciliation, makes the day stop counting as fulfilled.
    """
    entry.attendance_status = attendance
    entry.attendance_confirmed_by = actor
    entry.attendance_confirmed_at = timezone.now()
    entry.attendance_note = note or ""
    entry.save(
        update_fields=[
            "attendance_status",
            "attendance_confirmed_by",
            "attendance_confirmed_at",
            "attendance_note",
            "updated_at",
        ]
    )
    sync_assignment_notifications(entry.assignment)
    if attendance == InternshipDailyLogEntry.ATTENDANCE_ABSENT:
        _notify_daily_log_divergence_to_directors(entry, actor=actor)
    domain_audit.log(
        "daily_log_entry_attendance_confirmed",
        actor=actor,
        entity=entry,
        metadata={
            "attendance": attendance,
            "actor_role": actor_role,
            "assignment_id": str(entry.assignment_id),
        },
    )


def _notify_extraordinary_entry_approved(entry, *, actor):
    if entry.source_type != InternshipDailyLogEntry.SOURCE_EXTRAORDINARY:
        return
    student = entry.assignment.enrollment.student_profile.user
    identity = notification_identities.daily_log_rejected(entry)
    create_notifications(
        recipients=[student],
        notification_type=NotificationType.EXTRAORDINARY_ENTRY_APPROVED,
        title="Registo extraordinário aprovado",
        message="Um registo extraordinário foi aprovado e passou a contar para o progresso.",
        link=student_daily_log_url(),
        actor=actor,
        send_email=False,
        dedupe_unread=True,
        metadata=identity.metadata,
        dedupe_key_fields=identity.dedupe_key_fields,
    )


def _notify_exception_rejected(exception, *, actor):
    student = exception.expected_day.assignment.enrollment.student_profile.user
    identity = notification_identities.exception_rejected(exception)
    create_notifications(
        recipients=[student],
        notification_type=NotificationType.EXCEPTION_REJECTED,
        title="Justificação rejeitada",
        message="Uma justificação foi rejeitada e precisa de atenção.",
        link=student_daily_log_url(),
        actor=actor,
        send_email=False,
        dedupe_unread=True,
        metadata=identity.metadata,
        dedupe_key_fields=identity.dedupe_key_fields,
    )


def _notify_exception_approved(exception, *, actor):
    student = exception.expected_day.assignment.enrollment.student_profile.user
    identity = notification_identities.exception_decision(exception)
    is_compensation = bool(exception.requires_compensation and exception.compensation_expected_day_id)
    create_notifications(
        recipients=[student],
        notification_type=(
            NotificationType.COMPENSATION_APPROVED
            if is_compensation
            else NotificationType.EXPECTED_DAY_EXCEPTION_APPROVED
        ),
        title="Compensação aprovada" if is_compensation else "Justificação aprovada",
        message=(
            "A folga foi aprovada e o dia de compensação ficou aberto."
            if is_compensation
            else "A justificação foi aprovada."
        ),
        link=student_daily_log_url(),
        actor=actor,
        send_email=False,
        dedupe_unread=True,
        metadata=identity.metadata,
        dedupe_key_fields=identity.dedupe_key_fields,
    )


def _notify_final_evaluation_pending(assignment, *, actor=None):
    """Phase 5 — re-route the "final evaluation is waiting" reminder.

    With an operational tutor, the tutor receives the actionable reminder
    (linking to the tutor namespace) and the institutional company
    receives an FYI copy. Without a tutor, behaviour is unchanged: the
    institutional company receives the actionable reminder.
    """
    from internships.permissions import assignment_has_operational_tutor
    from users.services.notification_targets import tutor_assignment_url

    company_user = getattr(getattr(assignment.internship, "company", None), "user", None)
    identity = notification_identities.final_evaluation_pending(assignment)
    actionable_metadata = {**identity.metadata, "notification_delivery": "actionable"}
    fyi_metadata = {**identity.metadata, "notification_delivery": "fyi"}
    created = []
    tutor = assignment.company_tutor if assignment_has_operational_tutor(assignment) else None
    if tutor:
        created.extend(
            create_notifications(
                recipients=[tutor],
                notification_type=NotificationType.FINAL_EVALUATION_PENDING,
                title="Avaliação final pendente",
                message="A avaliação final do estágio está pendente de submissão.",
                link=tutor_assignment_url(assignment),
                actor=actor,
                send_email=False,
                dedupe_unread=True,
                metadata=actionable_metadata,
                dedupe_key_fields=identity.dedupe_key_fields,
            )
        )
        if company_user:
            created.extend(
                create_notifications(
                    recipients=[company_user],
                    notification_type=NotificationType.FINAL_EVALUATION_PENDING,
                    title="Avaliação final pendente (delegada ao tutor)",
                    message="A avaliação final está delegada ao tutor da empresa.",
                    link=company_assignment_url(assignment),
                    actor=actor,
                    send_email=False,
                    dedupe_unread=True,
                    metadata=fyi_metadata,
                    dedupe_key_fields=identity.dedupe_key_fields,
                )
            )
        return created
    if not company_user:
        return []
    return create_notifications(
        recipients=[company_user],
        notification_type=NotificationType.FINAL_EVALUATION_PENDING,
        title="Avaliação final pendente",
        message="A avaliação final do estágio está pendente de submissão.",
        link=company_assignment_url(assignment),
        actor=actor,
        send_email=False,
        dedupe_unread=True,
        metadata=actionable_metadata,
        dedupe_key_fields=identity.dedupe_key_fields,
    )


def _cleanup_final_evaluation_pending(assignment):
    from users.services.notification_targets import tutor_assignment_url

    company_user = getattr(getattr(assignment.internship, "company", None), "user", None)
    tutor_user = assignment.company_tutor
    identity = notification_identities.final_evaluation_pending(assignment)
    updated = 0
    for recipient, link in (
        (company_user, company_assignment_url(assignment) if company_user else None),
        (tutor_user, tutor_assignment_url(assignment) if tutor_user else None),
    ):
        if not recipient or not link:
            continue
        cleaned = mark_unread_notifications_read(
            recipients=[recipient],
            notification_type=NotificationType.FINAL_EVALUATION_PENDING,
            link=link,
            metadata=identity.metadata,
        )
        if not cleaned:
            cleaned = mark_unread_notifications_read(
                recipients=[recipient],
                notification_type=NotificationType.FINAL_EVALUATION_PENDING,
                link=link,
            )
        updated += cleaned or 0
    return updated


def _notify_final_evaluation_submitted_by_tutor(assignment, *, actor=None):
    """Phase 5 — fan out an FYI when the tutor submits the final evaluation."""
    from users.services.notification_targets import tutor_assignment_url

    company_user = getattr(getattr(assignment.internship, "company", None), "user", None)
    managers = assignment_operational_director_users(assignment)
    directors = [user for user in managers if getattr(user, "role", None) != "super_director"]
    tutor = assignment.company_tutor
    tutor_label = ""
    if tutor:
        tutor_label = (tutor.get_full_name() or "").strip() or tutor.email or "tutor"
    fyi_message = (
        f"O tutor {tutor_label} submeteu a avaliação final do estágio "
        f"{assignment.internship.title}."
        if tutor_label
        else f"A avaliação final do estágio {assignment.internship.title} foi submetida pelo tutor."
    )
    created: list = []
    if company_user:
        created.extend(
            create_notifications(
                recipients=[company_user],
                notification_type=NotificationType.FINAL_EVALUATION_SUBMITTED_BY_TUTOR,
                title="Avaliação final submetida pelo tutor",
                message=fyi_message,
                link=company_assignment_url(assignment),
                email_subject="Avaliação final submetida pelo tutor",
                actor=actor,
            )
        )
    if directors:
        created.extend(
            create_notifications(
                recipients=directors,
                notification_type=NotificationType.FINAL_EVALUATION_SUBMITTED_BY_TUTOR,
                title="Avaliação final submetida pelo tutor",
                message=fyi_message,
                link=director_assignment_url(assignment),
                email_subject="Avaliação final submetida pelo tutor",
                actor=actor,
            )
        )
    return created


def _cleanup_daily_log_rejected(entry):
    student = entry.assignment.enrollment.student_profile.user
    identity = notification_identities.daily_log_rejected(entry)
    return mark_unread_notifications_read(
        recipients=[student],
        notification_type=NotificationType.DAILY_LOG_REJECTED,
        link=student_daily_log_url(),
        metadata=identity.metadata,
    )


def _cleanup_exception_rejected(exception):
    student = exception.expected_day.assignment.enrollment.student_profile.user
    identity = notification_identities.exception_rejected(exception)
    return mark_unread_notifications_read(
        recipients=[student],
        notification_type=NotificationType.EXCEPTION_REJECTED,
        link=student_daily_log_url(),
        metadata=identity.metadata,
    )


def _filter_by_explicit_school_year(queryset, *, school_year, field_name="school_year", legacy_created_at_field="created_at"):
    if school_year is None:
        return queryset

    legacy_qs = queryset.filter(**{f"{field_name}__isnull": True})
    if legacy_qs.exists():
        logger.warning(
            "internship_school_year_filter_uses_legacy_timestamp_fallback",
            extra={
                "model": queryset.model.__name__,
                "school_year": school_year.code,
            },
        )

    legacy_filter = (
        Q(**{f"{field_name}__isnull": True})
        & Q(**{f"{legacy_created_at_field}__date__gte": school_year.starts_on})
        & Q(**{f"{legacy_created_at_field}__date__lte": school_year.ends_on})
    )
    return queryset.filter(Q(**{field_name: school_year}) | legacy_filter)


def _company_scope_removal_conflicts(*, company, school_year, removed_course_ids):
    if not company or not school_year or not removed_course_ids:
        return []

    blocked_course_ids = set(
        InternshipAssignment.objects.filter(
            internship__company=company,
            internship__course_id__in=removed_course_ids,
            enrollment__school_year=school_year,
            status__in=[
                InternshipAssignment.STATUS_PROPOSED,
                InternshipAssignment.STATUS_ACCEPTED,
            ],
        ).values_list("internship__course_id", flat=True)
    )
    if not blocked_course_ids:
        return []

    courses_by_id = {
        course.id: f"{course.name} ({course.code})" if course.code else course.name
        for course in Course.objects.filter(id__in=blocked_course_ids)
    }
    return [courses_by_id[course_id] for course_id in sorted(blocked_course_ids) if course_id in courses_by_id]


def _create_assignment_record(*, actor, internship, enrollment, note=""):
    if internship.archived_at:
        raise ConflictError("Archived internships cannot receive assignments.")
    # Uma proposta passa a `active` assim que o primeiro aluno aceita, mas pode
    # ainda ter vagas livres. Permitir novas propostas enquanto houver vagas.
    if internship.status not in {Internship.STATUS_APPROVED, Internship.STATUS_ACTIVE}:
        raise ConflictError("Only approved or active internships can receive assignments.")
    if not enrollment:
        raise ValidationError({"student": "Matrícula anual obrigatória para criar a atribuição."})
    if enrollment.course_id != internship.course_id:
        raise ValidationError({"student": "A matrícula do aluno não corresponde ao curso deste estágio."})
    if enrollment.school_year.status == "closed":
        raise ValidationError({"school_year": "Ano letivo fechado: não é possível criar atribuições."})

    existing = InternshipAssignment.objects.filter(
        internship=internship,
        enrollment=enrollment,
        status__in=[InternshipAssignment.STATUS_PROPOSED, InternshipAssignment.STATUS_ACCEPTED],
    )
    if existing.exists():
        raise ConflictError("Student already has a pending or accepted assignment for this internship.")

    reserved = InternshipAssignment.objects.filter(
        internship=internship,
        status__in=InternshipAssignment.SLOT_OCCUPYING_STATUSES,
    ).count()
    if reserved >= internship.slots:
        raise ConflictError("No slots available for this internship.")

    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=actor,
        note=note or "",
    )
    sync_assignment_operational_state(assignment)
    domain_audit.log(
        "proposal_created",
        actor=actor,
        entity=assignment,
        metadata={"status": assignment.status},
    )
    return assignment


def _transition_assignment_status(*args, **kwargs):
    # Transitional wrapper kept while internships.views is split incrementally.
    return transition_assignment_status(*args, **kwargs)


_ACTIVE_COMPANY_TUTOR_ASSIGNMENT_STATUSES = (
    InternshipAssignment.STATUS_PROPOSED,
    InternshipAssignment.STATUS_ACCEPTED,
    InternshipAssignment.STATUS_INTERRUPTION_REQUESTED,
)


class DirectorCompanyTutorDirectCreateSerializer(serializers.Serializer):
    first_name = serializers.CharField(max_length=150)
    last_name = serializers.CharField(max_length=150)
    email = serializers.EmailField()
    phone = serializers.CharField(max_length=50)
    position = serializers.CharField(max_length=120)
    default_location = serializers.IntegerField(required=False, allow_null=True)
    temporary_password = serializers.CharField(required=False, allow_blank=True, min_length=8)

    def validate_email(self, value):
        normalized = (value or "").strip().lower()
        if get_user_model().objects.filter(email__iexact=normalized).exists():
            raise serializers.ValidationError("Já existe um utilizador com este email.")
        return normalized

    def validate(self, attrs):
        company = self.context["company"]
        errors = {}
        for field, message in {
            "first_name": "Primeiro nome obrigatório.",
            "last_name": "Apelido obrigatório.",
            "phone": "Telefone obrigatório.",
            "position": "Cargo/função obrigatório.",
        }.items():
            if not str(attrs.get(field) or "").strip():
                errors[field] = message

        location = None
        location_id = attrs.get("default_location")
        if location_id:
            location = CompanyLocation.objects.filter(pk=location_id, company=company).first()
            if location is None:
                errors["default_location"] = "A unidade selecionada não pertence à empresa."
        elif CompanyLocation.objects.filter(company=company, is_active=True).exists():
            errors["default_location"] = "Unidade obrigatória quando a empresa tem unidades ativas."
        if errors:
            raise serializers.ValidationError(errors)
        attrs["default_location_obj"] = location
        return attrs


def _derive_tutor_username(email):
    base = (email or "").split("@", 1)[0] or "tutor"
    candidate = base
    suffix = 1
    UserModel = get_user_model()
    while UserModel.objects.filter(username=candidate).exists():
        suffix += 1
        candidate = f"{base}{suffix}"
    return candidate


def _company_tutor_source_for_actor(actor):
    role = getattr(actor, "role", "")
    if role == "super_director":
        return "created_by_super_director"
    if role == "company":
        return "created_by_company"
    return "created_by_director"


class CompanyProfileViewSet(CourseScopedQuerysetMixin, viewsets.ModelViewSet):
    queryset = CompanyProfile.objects.select_related("user", "approved_by")
    serializer_class = CompanyProfileSerializer
    lookup_field = "uuid"
    lookup_url_kwarg = "uuid"
    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get_permissions(self):
        if self.action in ["list", "retrieve", "activate", "activate_active_school_year"]:
            return [IsAuthenticated(), IsDirectorOrAdmin()]
        if self.action in ["review"]:
            return [IsAuthenticated(), IsDirectorOrAdmin()]
        if self.action in ["me", "status"]:
            return [IsAuthenticated(), IsCompanyUser()]
        if self.action in [
            "catalog",
            "lookup_by_nif",
            "request_course_association",
            "pending_association_requests",
            "approve_association_request",
            "reject_association_request",
        ]:
            return [IsAuthenticated(), IsDirectorOrAdmin()]
        return [IsAuthenticated(), IsDirectorOrAdmin()]

    def _require_super_director(self, request, *, action_label: str):
        if get_request_acting_context(request, request.user) != SUPER_DIRECTOR_CONTEXT:
            raise PermissionDenied(f"Apenas o Super Diretor pode {action_label}.")

    def _ensure_school_can_create_company_proposal(self, request, profile, serializer):
        from users.services.director_state import resolve_director_operational_state

        acting_context = get_request_acting_context(request, request.user)
        if acting_context not in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}:
            raise PermissionDenied("Apenas o Diretor de Curso ou Super Diretor pode criar propostas em nome da empresa.")

        school_year = get_effective_school_year(request)
        if acting_context == DIRECTOR_CONTEXT:
            state = resolve_director_operational_state(request.user, school_year=school_year)
            if not state or not state.get("can_manage_assignments"):
                raise PermissionDenied("O Diretor de Curso não tem escopo operacional completo para criar propostas.")

        course = serializer.validated_data.get("course")
        allowed_course_ids = user_policies.resolve_manageable_course_ids_for_actor(
            request.user,
            school_year=school_year.code,
            request=request,
            acting_context=acting_context,
        )
        if allowed_course_ids is not None and course.id not in set(allowed_course_ids):
            raise PermissionDenied("Não pode criar propostas para cursos fora do seu âmbito operacional.")
        if not company_course_allowed(company=profile, course=course, school_year=school_year):
            raise PermissionDenied("Curso não permitido para esta empresa.")
        if profile.status != CompanyProfile.STATUS_APPROVED:
            raise PermissionDenied("A empresa tem de estar aprovada para receber propostas.")
        return acting_context, school_year

    def _ensure_school_can_create_operational_assignment(self, request, profile, serializer):
        from users.services.director_state import resolve_director_operational_state

        acting_context = get_request_acting_context(request, request.user)
        if acting_context not in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}:
            raise PermissionDenied("Apenas o Diretor de Curso ou Super Diretor pode criar colocações.")

        school_year = get_effective_school_year(request)
        if acting_context == DIRECTOR_CONTEXT:
            state = resolve_director_operational_state(request.user, school_year=school_year)
            if not state or not state.get("can_manage_assignments"):
                raise PermissionDenied("O Diretor de Curso não tem escopo operacional completo para criar colocações.")

        course = serializer.validated_data.get("course")
        allowed_course_ids = user_policies.resolve_manageable_course_ids_for_actor(
            request.user,
            school_year=school_year.code,
            request=request,
            acting_context=acting_context,
        )
        if allowed_course_ids is not None and course.id not in set(allowed_course_ids):
            raise PermissionDenied("Não pode criar colocações para cursos fora do seu âmbito operacional.")
        if not company_course_allowed(company=profile, course=course, school_year=school_year):
            raise PermissionDenied("Curso não permitido para esta empresa.")
        if profile.status != CompanyProfile.STATUS_APPROVED:
            raise PermissionDenied("A empresa tem de estar aprovada para receber colocações.")
        return acting_context, school_year

    def get_queryset(self):
        user = self.request.user
        acting_context = get_request_acting_context(self.request, user)
        requested_context = normalize_acting_context(
            self.request.headers.get(ACTING_CONTEXT_HEADER)
            or self.request.META.get(f"HTTP_{ACTING_CONTEXT_HEADER.upper().replace('-', '_')}")
        )
        effective_year = None
        if user.is_authenticated and (user.is_staff or acting_context in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}):
            try:
                effective_year = get_effective_school_year(self.request)
            except ValidationError:
                effective_year = None
        if user.is_staff:
            qs = self.queryset
        elif acting_context == SUPER_DIRECTOR_CONTEXT:
            # ``super_director`` is a platform-global responsibility: SuperDC
            # sees every company regardless of operational-group memberships.
            qs = self.queryset
        elif acting_context == DIRECTOR_CONTEXT:
            qs = self.queryset
            if requested_context:
                resolved_contexts = {acting_context}
            else:
                resolved_contexts = get_allowed_acting_contexts(user) & {DIRECTOR_CONTEXT}
                if not resolved_contexts:
                    resolved_contexts = {acting_context}
            course_ids = set()
            for context in resolved_contexts:
                scoped_ids = user_policies.director_course_ids(
                    user,
                    school_year=effective_year.code if effective_year else None,
                    request=self.request,
                    acting_context=context,
                )
                if scoped_ids:
                    course_ids.update(scoped_ids)
            qs = filter_companies_for_director_visibility(
                qs,
                course_ids=course_ids,
                school_year=effective_year,
            )
        else:
            return CompanyProfile.objects.none()

        active_school_year = None
        try:
            active_school_year = get_active_school_year()
        except ActiveSchoolYearResolutionError:
            active_school_year = None

        if active_school_year is not None:
            active_activation_qs = CompanySchoolYearActivation.objects.filter(
                company_id=OuterRef("pk"),
                school_year=active_school_year,
                is_active=True,
            )
            active_activation_at_qs = (
                CompanySchoolYearActivation.objects.filter(
                    company_id=OuterRef("pk"),
                    school_year=active_school_year,
                    is_active=True,
                )
                .values("activated_at")[:1]
            )
            qs = qs.annotate(
                active_in_active_school_year=Exists(active_activation_qs),
                active_in_active_school_year_activated_at=Subquery(active_activation_at_qs),
                active_school_year_code=Value(active_school_year.code),
            )
        else:
            qs = qs.annotate(
                active_in_active_school_year=Value(False, output_field=BooleanField()),
                active_in_active_school_year_activated_at=Value(None, output_field=DateTimeField()),
                active_school_year_code=Value(""),
            )

        raw_status_param = (self.request.query_params.get("status") or "").strip()
        if raw_status_param:
            normalized_status_param = {
                "pending_review": CompanyProfile.STATUS_PENDING,
                "approved": CompanyProfile.STATUS_APPROVED,
                "rejected": CompanyProfile.STATUS_REJECTED,
            }.get(raw_status_param.lower(), raw_status_param.upper())
            allowed = {CompanyProfile.STATUS_PENDING, CompanyProfile.STATUS_APPROVED, CompanyProfile.STATUS_REJECTED}
            if normalized_status_param in allowed:
                qs = qs.filter(status=normalized_status_param)

        activation_param = (self.request.query_params.get("activation_status") or "").strip().lower()
        if activation_param:
            allowed = {CompanyProfile.ACTIVATION_ONBOARDING, CompanyProfile.ACTIVATION_ACTIVE}
            if activation_param in allowed:
                qs = qs.filter(activation_status=activation_param)

        validation_ready_param = (self.request.query_params.get("validation_ready") or "").strip().lower()
        if validation_ready_param in {"1", "true", "yes", "ready"}:
            qs = qs.filter(status=CompanyProfile.STATUS_PENDING, profile_completed=True)
        elif validation_ready_param in {"0", "false", "no", "incomplete"}:
            qs = qs.filter(status=CompanyProfile.STATUS_PENDING, profile_completed=False)

        active_in_active_school_year = (self.request.query_params.get("active_in_active_school_year") or "").strip().lower()
        if active_in_active_school_year in {"1", "true", "yes"}:
            qs = qs.filter(active_in_active_school_year=True)
        elif active_in_active_school_year in {"0", "false", "no"}:
            qs = qs.filter(active_in_active_school_year=False)

        search = (self.request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(legal_name__icontains=search)
                | Q(trade_name__icontains=search)
                | Q(company_email__icontains=search)
                | Q(contact_email__icontains=search)
                | Q(contact_name__icontains=search)
                | Q(nif__icontains=search)
            )

        return qs.order_by("legal_name", "id")

    def _director_catalog_course_ids(self, request, school_year):
        allowed = user_policies.resolve_manageable_course_ids_for_actor(
            request.user,
            school_year=school_year.code if school_year else None,
            request=request,
            acting_context=DIRECTOR_CONTEXT,
        )
        if allowed is None:
            return None
        return {int(course_id) for course_id in allowed}

    def _catalog_target_course_id(self, request, allowed_course_ids):
        if allowed_course_ids is None:
            return None
        requested_course_id = request.query_params.get("course_id") or request.query_params.get("course")
        if requested_course_id:
            try:
                requested_course_id = int(requested_course_id)
            except (TypeError, ValueError):
                raise ValidationError({"course_id": "Curso inválido."})
            if requested_course_id not in allowed_course_ids:
                raise PermissionDenied("Não pode consultar catálogo para cursos fora do seu âmbito operacional.")
            return requested_course_id
        if len(allowed_course_ids) == 1:
            return next(iter(allowed_course_ids))
        return None

    def _catalog_action(self, *, company, annual_active, associated, pending, target_course_id):
        if associated:
            return "already_associated"
        if pending:
            return "pending_request"
        if company.activation_status != CompanyProfile.ACTIVATION_ACTIVE or not annual_active:
            return "inactive"
        if target_course_id:
            return "request_association"
        return "consult"

    @action(detail=False, methods=["get"], url_path="catalog")
    def catalog(self, request, **kwargs):
        acting_context = get_request_acting_context(request, request.user)
        if acting_context != DIRECTOR_CONTEXT:
            raise PermissionDenied("Apenas o Diretor de Curso pode consultar o catálogo de empresas.")

        try:
            school_year = get_active_school_year()
        except ActiveSchoolYearResolutionError:
            return Response(
                {"detail": "Não existe um ano letivo ativo. Ative primeiro um ano letivo."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        allowed_course_ids = self._director_catalog_course_ids(request, school_year)
        if not allowed_course_ids:
            raise PermissionDenied("Não tem cursos ativos para consultar o catálogo.")
        target_course_id = self._catalog_target_course_id(request, allowed_course_ids)

        annual_activation_qs = CompanySchoolYearActivation.objects.filter(
            company_id=OuterRef("pk"),
            school_year=school_year,
            is_active=True,
        )
        qs = (
            CompanyProfile.objects.filter(status=CompanyProfile.STATUS_APPROVED)
            .annotate(
                active_in_active_school_year=Exists(annual_activation_qs),
                active_school_year_code=Value(school_year.code),
            )
            .order_by("legal_name", "trade_name", "name", "id")
        )

        name = (request.query_params.get("name") or request.query_params.get("search") or "").strip()
        if name:
            qs = qs.filter(
                Q(legal_name__icontains=name)
                | Q(trade_name__icontains=name)
                | Q(nome_empresa__icontains=name)
                | Q(name__icontains=name)
            )

        nif = (request.query_params.get("nif") or request.query_params.get("vat_number") or "").strip()
        if nif:
            qs = qs.filter(nif__icontains=nif)

        course_filter = request.query_params.get("authorized_course_id") or request.query_params.get("area_course_id")
        if course_filter:
            try:
                course_filter = int(course_filter)
            except (TypeError, ValueError):
                raise ValidationError({"authorized_course_id": "Curso inválido."})
            qs = qs.filter(
                company_course_scopes__course_id=course_filter,
                company_course_scopes__school_year=school_year,
                company_course_scopes__is_active=True,
            ).distinct()

        operational_state = (
            request.query_params.get("operational_state")
            or request.query_params.get("state")
            or ""
        ).strip().lower()
        if operational_state in {"active", "ativa", "available"}:
            qs = qs.filter(
                activation_status=CompanyProfile.ACTIVATION_ACTIVE,
                active_in_active_school_year=True,
            )
        elif operational_state in {"inactive", "inativa"}:
            qs = qs.filter(
                Q(active_in_active_school_year=False)
                | ~Q(activation_status=CompanyProfile.ACTIVATION_ACTIVE)
            )

        association_state = (
            request.query_params.get("association_state")
            or request.query_params.get("my_course_state")
            or ""
        ).strip().lower()
        if association_state:
            relation_course_ids = [target_course_id] if target_course_id else list(allowed_course_ids)
            associated_qs = CompanyCourseScope.objects.filter(
                company_id=OuterRef("pk"),
                school_year=school_year,
                course_id__in=relation_course_ids,
                is_active=True,
            )
            pending_qs = CompanyCourseAssociationRequest.objects.filter(
                company_id=OuterRef("pk"),
                school_year=school_year,
                course_id__in=relation_course_ids,
                status=CompanyCourseAssociationRequest.STATUS_PENDING,
            )
            qs = qs.annotate(
                catalog_associated=Exists(associated_qs),
                catalog_pending=Exists(pending_qs),
            )
            if association_state in {"associated", "already_associated"}:
                qs = qs.filter(catalog_associated=True)
            elif association_state in {"pending", "pending_request"}:
                qs = qs.filter(catalog_associated=False, catalog_pending=True)
            elif association_state in {"available", "available_to_request"}:
                qs = qs.filter(
                    catalog_associated=False,
                    catalog_pending=False,
                    activation_status=CompanyProfile.ACTIVATION_ACTIVE,
                    active_in_active_school_year=True,
                )
            elif association_state == "inactive":
                qs = qs.filter(catalog_associated=False, catalog_pending=False).filter(
                    Q(active_in_active_school_year=False)
                    | ~Q(activation_status=CompanyProfile.ACTIVATION_ACTIVE)
                )

        page = self.paginate_queryset(qs)
        companies = list(page if page is not None else qs)
        company_ids = [company.id for company in companies]
        scope_rows = (
            CompanyCourseScope.objects.filter(
                company_id__in=company_ids,
                school_year=school_year,
                is_active=True,
            )
            .select_related("course")
            .order_by("course__name")
        )
        scopes_by_company: dict[int, list[CompanyCourseScope]] = {}
        for scope in scope_rows:
            scopes_by_company.setdefault(scope.company_id, []).append(scope)

        pending_rows = CompanyCourseAssociationRequest.objects.filter(
            company_id__in=company_ids,
            school_year=school_year,
            course_id__in=allowed_course_ids,
            status=CompanyCourseAssociationRequest.STATUS_PENDING,
        )
        pending_by_company: dict[int, set[int]] = {}
        for row in pending_rows.values("company_id", "course_id"):
            pending_by_company.setdefault(row["company_id"], set()).add(row["course_id"])

        results = []
        for company in companies:
            scopes = scopes_by_company.get(company.id, [])
            associated_course_ids = {scope.course_id for scope in scopes if scope.course_id in allowed_course_ids}
            pending_course_ids = pending_by_company.get(company.id, set())
            associated = bool(
                target_course_id in associated_course_ids
                if target_course_id
                else associated_course_ids
            )
            pending = bool(
                target_course_id in pending_course_ids
                if target_course_id
                else pending_course_ids
            )
            annual_active = bool(getattr(company, "active_in_active_school_year", False))
            action = self._catalog_action(
                company=company,
                annual_active=annual_active,
                associated=associated,
                pending=pending,
                target_course_id=target_course_id,
            )
            state = (
                "associated"
                if associated
                else "pending"
                if pending
                else "inactive"
                if action == "inactive"
                else "available"
            )
            results.append(
                {
                    "id": company.id,
                    "uuid": str(company.uuid),
                    "name": company.legal_name or company.trade_name or company.nome_empresa or company.name,
                    "legal_name": company.legal_name or "",
                    "trade_name": company.trade_name or "",
                    "nif": company.nif,
                    "locality": company.city or "",
                    "address_line": company.address_line or "",
                    "postal_code": company.postal_code or "",
                    "city": company.city or "",
                    "phone": company.phone or "",
                    "website": company.website or "",
                    "company_email": company.company_email or "",
                    "contact_name": company.contact_name or "",
                    "contact_role": company.contact_role or "",
                    "contact_email": company.contact_email or "",
                    "contact_mobile": company.contact_mobile or "",
                    "account_status": company.status,
                    "activation_status": company.activation_status,
                    "active_school_year_code": school_year.code,
                    "annual_status": "active" if annual_active else "inactive",
                    "authorized_courses": [
                        {
                            "id": scope.course.id,
                            "name": scope.course.name,
                            "code": scope.course.code,
                        }
                        for scope in scopes
                    ],
                    "is_associated_to_my_course": associated,
                    "has_pending_request_for_my_course": pending,
                    "target_course_id": target_course_id,
                    "my_course_state": state,
                    "available_action": action,
                }
            )

        if page is not None:
            return self.get_paginated_response(results)
        return Response({"results": results, "count": len(results)})

    def create(self, request, *args, **kwargs):
        acting_context = get_request_acting_context(request, request.user)
        if acting_context not in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}:
            raise PermissionDenied("Apenas o Diretor de Curso ou Super Diretor pode adicionar empresas manualmente.")
        serializer = DirectorManagedCompanyCreateSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        school_year = data["school_year_obj"]
        courses = data["courses"]
        allowed_course_ids = user_policies.resolve_manageable_course_ids_for_actor(
            request.user,
            school_year=school_year.code,
            request=request,
            acting_context=acting_context,
        )
        if allowed_course_ids is not None:
            requested_course_ids = {course.id for course in courses}
            if not requested_course_ids.issubset(set(allowed_course_ids)):
                raise PermissionDenied("Não pode associar cursos fora do seu âmbito operacional.")

        if acting_context == DIRECTOR_CONTEXT:
            if len(courses) != 1:
                raise ValidationError(
                    {"course_ids": "Indique exatamente um curso (o seu curso) ao adicionar uma empresa."}
                )
            return self._create_manual_company(
                request,
                data=data,
                school_year=school_year,
                courses=courses,
                acting_context=acting_context,
                activate_now=False,
            )

        activate_now = request.data.get("activate_now")
        if isinstance(activate_now, str):
            activate_now = activate_now.strip().lower() in {"1", "true", "yes"}
        elif activate_now is None:
            activate_now = True
        else:
            activate_now = bool(activate_now)
        return self._create_manual_company(
            request,
            data=data,
            school_year=school_year,
            courses=courses,
            acting_context=acting_context,
            activate_now=activate_now,
        )

    def _create_manual_company(
        self,
        request,
        *,
        data,
        school_year,
        courses,
        acting_context,
        activate_now,
    ):
        from users.services.company_association_notifications import (
            notify_super_directors_company_manual_created,
        )

        lookup_meta = data.get("lookup_meta") or {}
        data_origin = {"source": "director_manual_create", **(data.get("data_origin") or {})}
        with transaction.atomic():
            profile = CompanyProfile.objects.create(
                user=None,
                managed_by=request.user,
                nif=data["vat_number"],
                legal_name=data["legal_name"],
                trade_name=data["legal_name"],
                nome_empresa=data["legal_name"],
                name=data["legal_name"],
                company_email=data["company_email"],
                email=data["company_email"],
                phone=(data.get("phone") or "").strip(),
                address_line=(data.get("address_line") or "").strip(),
                contact_name=data["contact_name"].strip(),
                contact_email=data["contact_email"],
                contact_mobile=(data.get("contact_mobile") or "").strip(),
                status=CompanyProfile.STATUS_APPROVED if activate_now else CompanyProfile.STATUS_PENDING,
                activation_status=(
                    CompanyProfile.ACTIVATION_ACTIVE
                    if activate_now
                    else CompanyProfile.ACTIVATION_ONBOARDING
                ),
                access_status=CompanyProfile.ACCESS_MANAGED_BY_SCHOOL,
                approved_at=timezone.now() if activate_now else None,
                approved_by=request.user if activate_now else None,
                tipo_validacao="automatic" if lookup_meta.get("provider") else "manual",
                data_origin=data_origin,
                lookup_meta=lookup_meta,
            )
            CompanyCourse.objects.bulk_create(
                [CompanyCourse(company=profile, course=course, is_active=True) for course in courses],
                ignore_conflicts=True,
            )
            if activate_now:
                CompanyCourseScope.objects.bulk_create(
                    [
                        CompanyCourseScope(
                            company=profile, course=course, school_year=school_year, is_active=True
                        )
                        for course in courses
                    ],
                    ignore_conflicts=True,
                )
                activate_company_for_school_year(
                    company=profile, school_year=school_year, actor=request.user
                )
            else:
                CompanyCourseAssociationRequest.objects.bulk_create(
                    [
                        CompanyCourseAssociationRequest(
                            company=profile,
                            course=course,
                            school_year=school_year,
                            requested_by=request.user,
                            status=CompanyCourseAssociationRequest.STATUS_PENDING,
                        )
                        for course in courses
                    ],
                    ignore_conflicts=True,
                )
            domain_audit.log(
                "company_created_by_school",
                actor=request.user,
                entity=profile,
                school_year=school_year,
                metadata={
                    "company_uuid": str(profile.uuid),
                    "created_by_context": acting_context,
                    "course_ids": [course.id for course in courses],
                    "access_status": profile.access_status,
                    "activate_now": activate_now,
                    "pending_review": not activate_now,
                },
            )

        if activate_now:
            self._send_access_activation_email(profile, request.user)
        else:
            for course in courses:
                notify_super_directors_company_manual_created(
                    company=profile,
                    course=course,
                    school_year=school_year,
                    actor=request.user,
                )

        return Response(
            CompanyProfileSerializer(
                profile, context={"request": request, "effective_school_year": school_year}
            ).data,
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs):
        raise MethodNotAllowed("PUT")

    def partial_update(self, request, *args, **kwargs):
        raise MethodNotAllowed("PATCH")

    def destroy(self, request, *args, **kwargs):
        raise MethodNotAllowed("DELETE")

    def _send_access_activation_email(self, profile, actor):
        if profile.user_id:
            raise ValidationError({"detail": "A empresa já tem uma conta associada."})
        CompanyAccessActivationToken.objects.filter(company=profile, used_at__isnull=True).update(used_at=timezone.now())
        raw_token, _token = CompanyAccessActivationToken.issue_for_company(profile, created_by=actor)
        activation_url = frontend_join(f"/company/activate/{raw_token}")
        send_transactional_email(
            to_email=profile.company_email,
            subject="Acesso opcional à plataforma de estágios",
            template_name_html="emails/company_manual_access_activation.html",
            template_name_txt="emails/company_manual_access_activation.txt",
            context={
                "company": profile,
                "activation_url": activation_url,
                "managed_by_name": (actor.get_full_name() or "").strip() or actor.email,
            },
        )
        profile.access_status = CompanyProfile.ACCESS_ACTIVATION_PENDING
        profile.activation_email_sent_at = timezone.now()
        profile.save(update_fields=["access_status", "activation_email_sent_at", "updated_at"])
        domain_audit.log(
            "company_access_activation_invite_sent",
            actor=actor,
            entity=profile,
            metadata={
                "company_uuid": str(profile.uuid),
                "recipient": profile.company_email,
                "source": "manual_access_activation",
            },
        )

    def _get_or_issue_access_activation_url(self, profile, actor):
        if profile.user_id:
            return ""
        CompanyAccessActivationToken.objects.filter(company=profile, used_at__isnull=True).update(used_at=timezone.now())
        raw_token, _token = CompanyAccessActivationToken.issue_for_company(profile, created_by=actor)
        profile.access_status = CompanyProfile.ACCESS_ACTIVATION_PENDING
        profile.activation_email_sent_at = timezone.now()
        profile.save(update_fields=["access_status", "activation_email_sent_at", "updated_at"])
        domain_audit.log(
            "company_access_activation_invite_sent",
            actor=actor,
            entity=profile,
            metadata={
                "company_uuid": str(profile.uuid),
                "recipient": profile.company_email or profile.contact_email,
                "source": "school_created_proposal",
            },
        )
        return frontend_join(f"/company/activate/{raw_token}")

    def _notify_school_created_company_proposal(self, profile, internship, *, actor):
        actor_name = (actor.get_full_name() or "").strip() or actor.email
        link = f"/company/internships/{internship.id}"
        if profile.user_id:
            create_notifications(
                recipients=[profile.user],
                notification_type=NotificationType.PROPOSAL_CREATED,
                title="Nova proposta registada para a empresa",
                message=(
                    f"Foi registada a proposta de estágio {internship.title} para a sua empresa "
                    f"por {actor_name}."
                ),
                link=link,
                actor=actor,
                send_email=False,
                dedupe_unread=True,
                metadata={
                    "internship_id": str(internship.id),
                    "company_id": profile.id,
                    "company_uuid": str(profile.uuid),
                    "source": internship.source,
                },
                dedupe_key_fields=["internship_id", "source"],
            )

        recipient = (profile.contact_email or profile.company_email or profile.email or "").strip()
        if not recipient:
            return
        activation_url = self._get_or_issue_access_activation_url(profile, actor)
        send_transactional_email(
            to_email=recipient,
            subject="Nova proposta de estágio registada para a sua empresa",
            template_name_html="emails/company_school_proposal_created.html",
            template_name_txt="emails/company_school_proposal_created.txt",
            context={
                "company": profile,
                "internship": internship,
                "actor_name": actor_name,
                "platform_name": get_platform_name(),
                "platform_url": frontend_join(link) if profile.user_id else "",
                "activation_url": activation_url,
            },
        )

    @action(detail=True, methods=["get", "post"], url_path="internship-proposals")
    def internship_proposals(self, request, uuid=None, **kwargs):
        profile = self.get_object()
        if request.method.lower() == "get":
            qs = (
                Internship.objects.select_related("company", "company__user", "created_by", "updated_by", "course", "school_year")
                .prefetch_related("schedule_days")
                .annotate(
                    occupied_slots_count=Count(
                        "assignments",
                        filter=Q(assignments__status__in=InternshipAssignment.SLOT_OCCUPYING_STATUSES),
                    )
                )
                .filter(company=profile, archived_at__isnull=True)
            )
            try:
                qs = _filter_by_explicit_school_year(qs, school_year=get_effective_school_year(request))
            except (ValidationError, DjangoValidationError):
                pass
            page = self.paginate_queryset(qs.order_by("-created_at"))
            serializer_context = {"request": request}
            if page is not None:
                serializer = InternshipSerializer(page, many=True, context=serializer_context)
                return self.get_paginated_response(serializer.data)
            serializer = InternshipSerializer(qs, many=True, context=serializer_context)
            return Response(serializer.data)

        serializer = InternshipCreateUpdateSerializer(
            data=request.data,
            context={
                "request": request,
                "proposal_company": profile,
                "created_on_behalf_of_company": True,
                "created_by_context": get_request_acting_context(request, request.user),
                "proposal_source": (
                    Internship.SOURCE_SUPER_DIRECTOR_CREATED
                    if get_request_acting_context(request, request.user) == SUPER_DIRECTOR_CONTEXT
                    else Internship.SOURCE_DIRECTOR_CREATED
                ),
            },
        )
        serializer.is_valid(raise_exception=True)
        acting_context, school_year = self._ensure_school_can_create_company_proposal(request, profile, serializer)
        with transaction.atomic():
            internship = serializer.save()
            domain_audit.log(
                "internship_proposal_created_on_behalf_of_company",
                actor=request.user,
                entity=internship,
                school_year=internship.school_year or school_year,
                course=internship.course,
                metadata={
                    "company_id": profile.id,
                    "company_uuid": str(profile.uuid),
                    "source": internship.source,
                    "created_by_context": acting_context,
                    "created_on_behalf_of_company": True,
                },
            )
        self._notify_school_created_company_proposal(profile, internship, actor=request.user)
        output = InternshipSerializer(internship, context={"request": request})
        return Response(output.data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="school-managed-assignments")
    def school_managed_assignments(self, request, uuid=None, **kwargs):
        profile = self.get_object()
        serializer = SchoolManagedAssignmentCreateSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        acting_context, school_year = self._ensure_school_can_create_operational_assignment(request, profile, serializer)
        data = serializer.validated_data
        student = data.get("student")
        opportunity_kwargs = dict(
            actor=request.user,
            company=profile,
            acting_context=acting_context,
            school_year=school_year,
            course=data["course"],
            title=data["title"],
            description=data["description"],
            location=data.get("location") or "",
            company_location=data.get("company_location"),
            slots=data.get("slots") or 1,
            final_start_date=data["final_start_date"],
            final_end_date=data["final_end_date"],
            final_weekdays=data["final_weekdays"],
            final_days=data["final_days"],
            final_time_start=data["final_time_start"],
            final_time_end=data["final_time_end"],
            final_break_minutes=data.get("final_break_minutes") or 0,
            required_total_minutes=data.get("required_total_minutes"),
        )
        if student is None:
            internship = create_school_internship_opportunity(**opportunity_kwargs)
            assignment = None
        else:
            assignment = create_school_managed_assignment(
                **opportunity_kwargs,
                student=student,
                note=data.get("note") or "",
            )
            internship = assignment.internship
        context = {"request": request}
        payload = {
            "internship": InternshipSerializer(internship, context=context).data,
            "assignment": AssignmentSerializer(assignment, context=context).data if assignment else None,
        }
        return Response(payload, status=status.HTTP_201_CREATED)

    @action(
        detail=True,
        methods=["patch"],
        url_path=r"school-internships/(?P<internship_id>[0-9a-f-]{36})",
    )
    def school_internship_update(self, request, uuid=None, internship_id=None, **kwargs):
        profile = self.get_object()
        internship = get_object_or_404(
            Internship.objects.select_related("company", "course", "school_year").filter(archived_at__isnull=True),
            pk=internship_id,
            company=profile,
        )
        if internship.source not in {
            Internship.SOURCE_DIRECTOR_CREATED,
            Internship.SOURCE_SUPER_DIRECTOR_CREATED,
        }:
            raise PermissionDenied("Esta oportunidade não foi criada pela escola.")

        serializer = SchoolInternshipOpportunityUpdateSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        acting_context, school_year = self._ensure_school_can_create_operational_assignment(request, profile, serializer)
        if internship.school_year_id and internship.school_year_id != school_year.id:
            raise PermissionDenied("Não pode editar oportunidades fora do ano letivo operacional.")
        data = serializer.validated_data
        updated = update_school_internship_opportunity(
            actor=request.user,
            internship=internship,
            title=data["title"],
            description=data["description"],
            location=data.get("location") or "",
            company_location=data.get("company_location"),
            slots=data.get("slots") or 1,
            final_start_date=data["final_start_date"],
            final_end_date=data["final_end_date"],
            final_weekdays=data["final_weekdays"],
            final_days=data["final_days"],
            final_time_start=data["final_time_start"],
            final_time_end=data["final_time_end"],
            final_break_minutes=data.get("final_break_minutes") or 0,
            required_total_minutes=data.get("required_total_minutes"),
            explicit_edit=bool(data.get("explicit_edit")),
            reason=data.get("reason") or "",
        )
        output = InternshipSerializer(updated, context={"request": request})
        return Response(output.data)

    @action(
        detail=True,
        methods=["post"],
        url_path=r"school-internships/(?P<internship_id>[0-9a-f-]{36})/assign-student",
    )
    def school_internship_assign_student(self, request, uuid=None, internship_id=None, **kwargs):
        profile = self.get_object()
        acting_context = get_request_acting_context(request, request.user)
        if acting_context not in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}:
            raise PermissionDenied("Apenas o Diretor de Curso ou Super Diretor pode atribuir alunos.")
        internship = get_object_or_404(
            Internship.objects.select_related("company", "course", "school_year").filter(archived_at__isnull=True),
            pk=internship_id,
            company=profile,
        )
        if internship.source not in {
            Internship.SOURCE_DIRECTOR_CREATED,
            Internship.SOURCE_SUPER_DIRECTOR_CREATED,
        }:
            raise PermissionDenied("Esta oportunidade não foi criada pela escola.")

        serializer = SchoolInternshipAssignStudentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        assignment = assign_student_to_school_internship(
            actor=request.user,
            internship=internship,
            student=data["student"],
            company_location=data.get("company_location"),
            note=data.get("note") or "",
        )
        output = AssignmentSerializer(assignment, context={"request": request})
        return Response(output.data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="send-access-activation")
    def send_access_activation(self, request, uuid=None, **kwargs):
        profile = self.get_object()
        if profile.user_id or profile.access_status == CompanyProfile.ACCESS_ACTIVE_WITH_ACCOUNT:
            raise ValidationError({"detail": "A empresa já tem acesso ativo."})
        if profile.access_status == CompanyProfile.ACCESS_DISABLED:
            raise ValidationError({"detail": "O acesso desta empresa está desativado."})
        self._send_access_activation_email(profile, request.user)
        serializer = CompanyProfileSerializer(profile, context={"request": request})
        return Response(serializer.data)

    @action(detail=False, methods=["get"], url_path="lookup-by-nif")
    def lookup_by_nif(self, request, **kwargs):
        nif = (request.query_params.get("nif") or "").strip()
        if not nif:
            raise ValidationError({"nif": "Parâmetro 'nif' é obrigatório."})
        if not nif.isdigit() or len(nif) != 9:
            raise ValidationError({"nif": "O NIF deve ter 9 dígitos."})
        try:
            company = CompanyProfile.objects.get(nif=nif)
        except CompanyProfile.DoesNotExist:
            return Response({"exists": False}, status=status.HTTP_200_OK)

        acting_context = get_request_acting_context(request, request.user)
        try:
            school_year = get_active_school_year()
        except ActiveSchoolYearResolutionError:
            school_year = None

        # Cursos autorizados visíveis ao ator
        scope_qs = CompanyCourseScope.objects.filter(company=company, is_active=True).select_related(
            "course", "school_year"
        )
        if school_year is not None:
            scope_qs = scope_qs.filter(school_year=school_year)

        visible_course_ids: set[int] | None = None
        if acting_context == DIRECTOR_CONTEXT:
            allowed = user_policies.resolve_manageable_course_ids_for_actor(
                request.user,
                school_year=school_year.code if school_year else None,
                request=request,
                acting_context=acting_context,
            )
            visible_course_ids = set(allowed or [])

        active_courses = []
        for scope in scope_qs:
            if visible_course_ids is not None and scope.course_id not in visible_course_ids:
                continue
            active_courses.append(
                {
                    "id": scope.course.id,
                    "name": scope.course.name,
                    "school_year_code": getattr(scope.school_year, "code", ""),
                }
            )

        pending_requests_qs = CompanyCourseAssociationRequest.objects.filter(
            company=company,
            status=CompanyCourseAssociationRequest.STATUS_PENDING,
        )
        if school_year is not None:
            pending_requests_qs = pending_requests_qs.filter(school_year=school_year)
        if visible_course_ids is not None:
            pending_requests_qs = pending_requests_qs.filter(course_id__in=visible_course_ids)
        pending_request_course_ids = list(pending_requests_qs.values_list("course_id", flat=True))

        # Director context: derive boolean shortcuts for the actor's course scope.
        already_active_for_my_course = False
        has_pending_request_for_my_course = False
        if acting_context == DIRECTOR_CONTEXT and visible_course_ids:
            already_active_for_my_course = any(
                scope.course_id in visible_course_ids for scope in scope_qs
            )
            has_pending_request_for_my_course = bool(pending_request_course_ids)

        payload = {
            "exists": True,
            "company": {
                "id": company.id,
                "uuid": str(company.uuid),
                "nif": company.nif,
                "legal_name": company.legal_name or company.nome_empresa or company.name,
                "trade_name": company.trade_name,
                "status": company.status,
                "activation_status": company.activation_status,
            },
            "active_courses_in_active_school_year": active_courses,
            "pending_association_request_course_ids": pending_request_course_ids,
            "active_school_year_code": getattr(school_year, "code", "") if school_year else "",
            "already_active_for_my_course": already_active_for_my_course,
            "has_pending_request_for_my_course": has_pending_request_for_my_course,
        }
        return Response(payload)

    @action(detail=True, methods=["post"], url_path="request-course-association")
    def request_course_association(self, request, uuid=None, **kwargs):
        from users.services.company_association_notifications import (
            notify_super_directors_course_association_requested,
        )

        acting_context = get_request_acting_context(request, request.user)
        if acting_context not in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}:
            raise PermissionDenied("Apenas o Diretor de Curso ou Super Diretor pode solicitar associação.")
        company = get_object_or_404(CompanyProfile.objects.all(), uuid=uuid)
        if company.status == CompanyProfile.STATUS_REJECTED:
            raise ValidationError({"detail": "Não pode pedir associação para uma empresa rejeitada."})
        if company.status == CompanyProfile.STATUS_APPROVED and company.activation_status != CompanyProfile.ACTIVATION_ACTIVE:
            raise ValidationError({"detail": "Esta empresa está inativa. Pode consultar os dados, mas não pode pedir associação."})

        course_id = request.data.get("course_id")
        try:
            course_id = int(course_id)
        except (TypeError, ValueError):
            raise ValidationError({"course_id": "course_id inteiro obrigatório."})
        try:
            course = Course.objects.get(id=course_id, active=True)
        except Course.DoesNotExist:
            raise ValidationError({"course_id": "Curso inválido."})

        try:
            school_year = get_active_school_year()
        except ActiveSchoolYearResolutionError:
            return Response(
                {"detail": "Não existe um ano letivo ativo. Ative primeiro um ano letivo."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        allowed_course_ids = user_policies.resolve_manageable_course_ids_for_actor(
            request.user,
            school_year=school_year.code,
            request=request,
            acting_context=acting_context,
        )
        if allowed_course_ids is not None and course.id not in set(allowed_course_ids):
            raise PermissionDenied("Não pode solicitar associação para cursos fora do seu âmbito operacional.")
        if company.status == CompanyProfile.STATUS_APPROVED and not CompanySchoolYearActivation.objects.filter(
            company=company,
            school_year=school_year,
            is_active=True,
        ).exists():
            raise ValidationError({"detail": "Esta empresa está inativa no ano letivo ativo. Pode consultar os dados, mas não pode pedir associação."})

        # Empresa já ativa para este curso/ano
        if CompanyCourseScope.objects.filter(
            company=company, course=course, school_year=school_year, is_active=True
        ).exists():
            return Response(
                {
                    "status": "already_active",
                    "detail": "Esta empresa já está ativa para o seu curso.",
                    "company_uuid": str(company.uuid),
                    "course_id": course.id,
                    "school_year_code": school_year.code,
                },
                status=status.HTTP_200_OK,
            )

        # Pedido pendente igual
        existing = CompanyCourseAssociationRequest.objects.filter(
            company=company,
            course=course,
            school_year=school_year,
            status=CompanyCourseAssociationRequest.STATUS_PENDING,
        ).first()
        if existing:
            return Response(
                {
                    "status": "already_pending",
                    "detail": "Já existe um pedido pendente para associar esta empresa ao seu curso.",
                    "request_id": existing.id,
                },
                status=status.HTTP_200_OK,
            )

        note = (request.data.get("note") or "").strip()
        with transaction.atomic():
            association_request = CompanyCourseAssociationRequest.objects.create(
                company=company,
                course=course,
                school_year=school_year,
                requested_by=request.user,
                status=CompanyCourseAssociationRequest.STATUS_PENDING,
                note=note,
            )
            domain_audit.log(
                "company_course_association_requested",
                actor=request.user,
                entity=company,
                school_year=school_year,
                course=course,
                metadata={
                    "company_uuid": str(company.uuid),
                    "association_request_id": association_request.id,
                    "requested_by_context": acting_context,
                },
            )
        notify_super_directors_course_association_requested(
            company=company,
            course=course,
            school_year=school_year,
            actor=request.user,
        )
        return Response(
            {
                "status": "pending",
                "detail": "Pedido criado. Aguarda aprovação do Super Diretor.",
                "request_id": association_request.id,
            },
            status=status.HTTP_201_CREATED,
        )

    @action(detail=False, methods=["get"], url_path="association-requests")
    def pending_association_requests(self, request, **kwargs):
        self._require_super_director(request, action_label="consultar pedidos de associação de empresas")
        qs = CompanyCourseAssociationRequest.objects.select_related(
            "company", "course", "school_year", "requested_by", "reviewed_by"
        ).order_by("status", "-created_at")

        status_filter = (request.query_params.get("status") or "").strip().lower()
        if status_filter in {
            CompanyCourseAssociationRequest.STATUS_PENDING,
            CompanyCourseAssociationRequest.STATUS_APPROVED,
            CompanyCourseAssociationRequest.STATUS_REJECTED,
        }:
            qs = qs.filter(status=status_filter)
        else:
            qs = qs.filter(status=CompanyCourseAssociationRequest.STATUS_PENDING)

        results = []
        for item in qs:
            results.append(
                {
                    "id": item.id,
                    "status": item.status,
                    "note": item.note,
                    "rejection_reason": item.rejection_reason,
                    "created_at": item.created_at,
                    "reviewed_at": item.reviewed_at,
                    "company": {
                        "id": item.company.id,
                        "uuid": str(item.company.uuid),
                        "legal_name": item.company.legal_name
                        or item.company.nome_empresa
                        or item.company.name,
                        "nif": item.company.nif,
                        "status": item.company.status,
                        "activation_status": item.company.activation_status,
                    },
                    "course": {"id": item.course.id, "name": item.course.name},
                    "school_year": {
                        "id": item.school_year.id,
                        "code": item.school_year.code,
                    },
                    "requested_by": (
                        {
                            "id": item.requested_by.id,
                            "name": (item.requested_by.get_full_name() or "").strip()
                            or item.requested_by.email,
                            "email": item.requested_by.email,
                        }
                        if item.requested_by_id
                        else None
                    ),
                    "reviewed_by": (
                        {
                            "id": item.reviewed_by.id,
                            "name": (item.reviewed_by.get_full_name() or "").strip()
                            or item.reviewed_by.email,
                            "email": item.reviewed_by.email,
                        }
                        if item.reviewed_by_id
                        else None
                    ),
                }
            )
        return Response({"results": results})

    @action(
        detail=False,
        methods=["post"],
        url_path=r"association-requests/(?P<request_id>\d+)/approve",
    )
    def approve_association_request(self, request, request_id=None, **kwargs):
        from users.services.company_association_notifications import (
            notify_director_company_approved_for_course,
        )

        self._require_super_director(request, action_label="aprovar pedidos de associação")
        try:
            association_request = CompanyCourseAssociationRequest.objects.select_related(
                "company", "course", "school_year", "requested_by"
            ).get(id=request_id)
        except CompanyCourseAssociationRequest.DoesNotExist:
            return Response({"detail": "Pedido não encontrado."}, status=status.HTTP_404_NOT_FOUND)

        if association_request.status != CompanyCourseAssociationRequest.STATUS_PENDING:
            return Response(
                {"detail": "Pedido já revisto."}, status=status.HTTP_400_BAD_REQUEST
            )

        profile = association_request.company
        course = association_request.course
        school_year = association_request.school_year

        with transaction.atomic():
            update_fields = []
            now = timezone.now()
            if profile.status != CompanyProfile.STATUS_APPROVED:
                profile.status = CompanyProfile.STATUS_APPROVED
                profile.approved_at = now
                profile.approved_by = request.user
                update_fields.extend(["status", "approved_at", "approved_by"])
            if profile.activation_status != CompanyProfile.ACTIVATION_ACTIVE:
                profile.activation_status = CompanyProfile.ACTIVATION_ACTIVE
                update_fields.append("activation_status")
            if update_fields:
                profile.save(update_fields=[*update_fields, "updated_at"])

            CompanyCourse.objects.get_or_create(
                company=profile, course=course, defaults={"is_active": True}
            )
            scope, scope_created = CompanyCourseScope.objects.get_or_create(
                company=profile,
                course=course,
                school_year=school_year,
                defaults={"is_active": True},
            )
            if not scope_created and not scope.is_active:
                scope.is_active = True
                scope.save(update_fields=["is_active", "updated_at"])
            activate_company_for_school_year(
                company=profile, school_year=school_year, actor=request.user
            )

            association_request.status = CompanyCourseAssociationRequest.STATUS_APPROVED
            association_request.reviewed_by = request.user
            association_request.reviewed_at = now
            association_request.save(
                update_fields=["status", "reviewed_by", "reviewed_at", "updated_at"]
            )
            domain_audit.log(
                "company_course_association_approved",
                actor=request.user,
                entity=profile,
                school_year=school_year,
                course=course,
                metadata={
                    "company_uuid": str(profile.uuid),
                    "association_request_id": association_request.id,
                    "requested_by_id": association_request.requested_by_id,
                },
            )

        if association_request.requested_by_id:
            notify_director_company_approved_for_course(
                company=profile,
                course=course,
                school_year=school_year,
                director=association_request.requested_by,
                actor=request.user,
            )
        return Response(
            {
                "status": CompanyCourseAssociationRequest.STATUS_APPROVED,
                "request_id": association_request.id,
                "company_uuid": str(profile.uuid),
                "course_id": course.id,
                "school_year_code": school_year.code,
            }
        )

    @action(
        detail=False,
        methods=["post"],
        url_path=r"association-requests/(?P<request_id>\d+)/reject",
    )
    def reject_association_request(self, request, request_id=None, **kwargs):
        from users.services.company_association_notifications import (
            notify_director_company_association_rejected,
        )

        self._require_super_director(request, action_label="rejeitar pedidos de associação")
        try:
            association_request = CompanyCourseAssociationRequest.objects.select_related(
                "company", "course", "school_year", "requested_by"
            ).get(id=request_id)
        except CompanyCourseAssociationRequest.DoesNotExist:
            return Response({"detail": "Pedido não encontrado."}, status=status.HTTP_404_NOT_FOUND)

        if association_request.status != CompanyCourseAssociationRequest.STATUS_PENDING:
            return Response(
                {"detail": "Pedido já revisto."}, status=status.HTTP_400_BAD_REQUEST
            )

        rejection_reason = (request.data.get("rejection_reason") or "").strip()

        with transaction.atomic():
            association_request.status = CompanyCourseAssociationRequest.STATUS_REJECTED
            association_request.reviewed_by = request.user
            association_request.reviewed_at = timezone.now()
            association_request.rejection_reason = rejection_reason
            association_request.save(
                update_fields=[
                    "status",
                    "reviewed_by",
                    "reviewed_at",
                    "rejection_reason",
                    "updated_at",
                ]
            )
            domain_audit.log(
                "company_course_association_rejected",
                actor=request.user,
                entity=association_request.company,
                school_year=association_request.school_year,
                course=association_request.course,
                metadata={
                    "company_uuid": str(association_request.company.uuid),
                    "association_request_id": association_request.id,
                    "rejection_reason": rejection_reason,
                    "requested_by_id": association_request.requested_by_id,
                },
            )

        if association_request.requested_by_id:
            notify_director_company_association_rejected(
                company=association_request.company,
                course=association_request.course,
                school_year=association_request.school_year,
                director=association_request.requested_by,
                actor=request.user,
                rejection_reason=rejection_reason,
            )
        return Response(
            {
                "status": CompanyCourseAssociationRequest.STATUS_REJECTED,
                "request_id": association_request.id,
                "rejection_reason": rejection_reason,
            }
        )

    def get_serializer_context(self):
        context = super().get_serializer_context()
        try:
            context["effective_school_year"] = resolve_company_scope_school_year(request=self.request)
        except (ValidationError, DjangoValidationError):
            context["effective_school_year"] = None
        return context

    def perform_update(self, serializer):
        instance = serializer.save()
        self._handle_onboarding_submission(instance)

    def _handle_onboarding_submission(self, instance):
        send_email = False
        with transaction.atomic():
            locked = CompanyProfile.objects.select_for_update().get(pk=instance.pk)
            completion_state = locked.completion_state()
            if locked.profile_completed != completion_state["is_complete"]:
                locked.profile_completed = completion_state["is_complete"]
                locked.save(update_fields=["profile_completed", "updated_at"])
            if completion_state["is_complete"] and not locked.onboarding_submission_notified:
                if locked.onboarding_submitted_at is None:
                    locked.onboarding_submitted_at = timezone.now()
                locked.onboarding_submission_notified = True
                locked.save(
                    update_fields=[
                        "onboarding_submitted_at",
                        "onboarding_submission_notified",
                        "updated_at",
                    ]
                )
                send_email = True
        if send_email:
            dispatch_notification(COMPANY_ONBOARDING_SUBMITTED_TO_DC, locked)

    @action(detail=False, methods=["get", "post", "patch"], url_path="me")
    def me(self, request):
        profile = CompanyProfile.objects.filter(user=request.user).first()
        if request.method == "GET":
            if not profile:
                return Response({"detail": "Company profile not found."}, status=status.HTTP_404_NOT_FOUND)
            serializer = self.get_serializer(profile)
            return Response(serializer.data)

        if request.method == "POST":
            if profile:
                return Response({"detail": "Company profile already exists."}, status=status.HTTP_400_BAD_REQUEST)
            serializer = self.get_serializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            instance = serializer.save(status=CompanyProfile.STATUS_PENDING)
            return Response(self.get_serializer(instance).data, status=status.HTTP_201_CREATED)

        if not profile:
            return Response({"detail": "Company profile not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = self.get_serializer(profile, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        self.perform_update(serializer)
        return Response(self.get_serializer(serializer.instance).data)

    @action(detail=False, methods=["get"], url_path="me/status")
    def status(self, request):
        profile = CompanyProfile.objects.filter(user=request.user).first()
        if not profile:
            return Response({"detail": "Company profile not found."}, status=status.HTTP_404_NOT_FOUND)
        completion_state = profile.completion_state()
        validation_ready = bool(
            profile.status == CompanyProfile.STATUS_PENDING
            and completion_state["is_complete"]
        )
        active_scope_count = 0
        try:
            active_school_year = get_active_school_year()
        except ActiveSchoolYearResolutionError:
            active_school_year = None
        if active_school_year is not None:
            active_scope_count = CompanyCourseScope.objects.filter(
                company=profile,
                school_year=active_school_year,
                is_active=True,
            ).count()
        return Response(
            {
                "status": COMPANY_STATUS_OUT.get(profile.status, profile.status),
                "activation_status": profile.activation_status,
                "active_in_active_school_year": self.get_serializer(profile).data.get("active_in_active_school_year", False),
                "active_school_year_code": self.get_serializer(profile).data.get("active_school_year_code", ""),
                "active_in_active_school_year_activated_at": self.get_serializer(profile).data.get(
                    "active_in_active_school_year_activated_at"
                ),
                "profile_completed": completion_state["is_complete"],
                "validation_ready": validation_ready,
                "missing_fields": completion_state["missing_fields"],
                "authorized_course_count": active_scope_count,
                "has_authorized_courses_in_active_school_year": active_scope_count > 0,
                "can_submit_offers": bool(
                    profile.status == CompanyProfile.STATUS_APPROVED
                    and completion_state["is_complete"]
                    and self.get_serializer(profile).data.get("active_school_year_participation", {}).get("is_active")
                    and active_scope_count > 0
                ),
                "rejection_reason": profile.rejection_reason or "",
                "onboarding_submitted_at": profile.onboarding_submitted_at,
                "onboarding_submission_notified": profile.onboarding_submission_notified,
            }
        )

    @action(detail=True, methods=["patch"], url_path="review")
    def review(self, request, uuid=None, **kwargs):
        self._require_super_director(request, action_label="validar contas de empresa")
        profile = self.get_object()
        previous_status = profile.status
        serializer = CompanyProfileReviewSerializer(
            profile, data=request.data, partial=True, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        try:
            instance = serializer.save()
        except ValidationError as exc:
            return Response(_validation_error_payload(exc), status=status.HTTP_400_BAD_REQUEST)
        if previous_status != instance.status:
            if instance.status == CompanyProfile.STATUS_APPROVED:
                dispatch_notification(COMPANY_APPROVED_ACCOUNT, instance, actor=request.user)
            if instance.status == CompanyProfile.STATUS_REJECTED:
                dispatch_notification(COMPANY_REJECTED_ACCOUNT, instance, actor=request.user)
        return Response(CompanyProfileSerializer(instance, context={"request": request}).data)

    @action(detail=True, methods=["patch"], url_path="activate")
    def activate(self, request, uuid=None, **kwargs):
        # Legacy compatibility alias: the old global activation route now
        # activates annual participation in the active school year.
        return self.activate_active_school_year(request, uuid=uuid, **kwargs)

    @action(detail=True, methods=["post"], url_path="activate-active-school-year")
    def activate_active_school_year(self, request, uuid=None, **kwargs):
        self._require_super_director(request, action_label="ativar empresas no ano letivo ativo")
        profile = self.get_object()
        if profile.status != CompanyProfile.STATUS_APPROVED:
            raise ValidationError({"detail": "A empresa tem de estar aprovada antes da ativação anual."})
        if not profile.profile_completed:
            raise ValidationError(
                {
                    "detail": "Complete o perfil da empresa antes da ativação anual.",
                    "missing_fields": get_missing_fields(profile),
                }
            )
        try:
            active_school_year = get_active_school_year()
        except ActiveSchoolYearResolutionError:
            return Response(
                {"detail": "Não existe um ano letivo ativo. Ative primeiro um ano letivo."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        activation, changed = activate_company_for_school_year(
            company=profile,
            school_year=active_school_year,
            actor=request.user,
        )
        if changed:
            notify_company_school_year_activation(activation=activation)

        profile = CompanyProfile.objects.get(pk=profile.pk)
        serializer = CompanyProfileSerializer(profile, context={"request": request})
        return Response(
            {
                **serializer.data,
                "activation_changed": changed,
                "active_school_year": active_school_year.code,
            }
        )

    @action(detail=True, methods=["post"], url_path="deactivate-active-school-year")
    def deactivate_active_school_year(self, request, uuid=None, **kwargs):
        self._require_super_director(request, action_label="desativar empresas no ano letivo ativo")
        profile = self.get_object()
        try:
            active_school_year = get_active_school_year()
        except ActiveSchoolYearResolutionError:
            return Response(
                {"detail": "Não existe um ano letivo ativo. Ative primeiro um ano letivo."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            _activation, changed = deactivate_company_for_school_year(
                company=profile,
                school_year=active_school_year,
                actor=request.user,
            )
        except ValidationError as exc:
            return Response(_validation_error_payload(exc), status=status.HTTP_400_BAD_REQUEST)

        profile = CompanyProfile.objects.get(pk=profile.pk)
        serializer = CompanyProfileSerializer(profile, context={"request": request})
        return Response(
            {
                **serializer.data,
                "activation_changed": changed,
                "active_school_year": active_school_year.code,
            }
        )

    @action(detail=True, methods=["get", "post"], url_path="operational-tutors")
    def operational_tutors(self, request, uuid=None, **kwargs):
        profile = self.get_object()
        if request.method == "GET":
            qs = (
                CompanyTutor.objects.select_related("user", "default_location")
                .filter(company=profile)
                .annotate(
                    assigned_assignments_count=Count("user__internship_assignments_as_tutor", distinct=True),
                    active_assignments_count=Count(
                        "user__internship_assignments_as_tutor",
                        filter=Q(
                            user__internship_assignments_as_tutor__status__in=_ACTIVE_COMPANY_TUTOR_ASSIGNMENT_STATUSES
                        ),
                        distinct=True,
                    ),
                )
                .order_by("-is_active", "user__last_name", "user__first_name", "user__email")
            )
            return Response(CompanyTutorReadSerializer(qs, many=True).data)

        serializer = DirectorCompanyTutorDirectCreateSerializer(
            data=request.data,
            context={"company": profile},
        )
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        with transaction.atomic():
            if not profile.uses_tutors:
                profile.uses_tutors = True
                profile.save(update_fields=["uses_tutors", "updated_at"])
                domain_audit.log(
                    "company_tutors_enabled",
                    actor=request.user,
                    entity=profile,
                    metadata={"source": "director_direct_tutor_create"},
                )
            user = get_user_model().objects.create(
                username=_derive_tutor_username(data["email"]),
                email=data["email"],
                first_name=data["first_name"].strip(),
                last_name=data["last_name"].strip(),
                role="company_tutor",
            )
            temporary_password = data.get("temporary_password") or ""
            if temporary_password:
                user.set_password(temporary_password)
            else:
                user.set_unusable_password()
            user.save(update_fields=["password"])
            tutor = CompanyTutor.objects.create(
                user=user,
                company=profile,
                default_location=data.get("default_location_obj"),
                phone=data["phone"].strip(),
                position=data["position"].strip(),
                invited_by=request.user,
            )
            domain_audit.log(
                "company_tutor_created",
                actor=request.user,
                entity=profile,
                metadata={
                    "event": _company_tutor_source_for_actor(request.user),
                    "tutor_id": tutor.id,
                    "user_id": user.id,
                    "email": user.email,
                },
            )
        annotated = (
            CompanyTutor.objects.select_related("user", "default_location")
            .annotate(
                assigned_assignments_count=Count("user__internship_assignments_as_tutor", distinct=True),
                active_assignments_count=Count(
                    "user__internship_assignments_as_tutor",
                    filter=Q(user__internship_assignments_as_tutor__status__in=_ACTIVE_COMPANY_TUTOR_ASSIGNMENT_STATUSES),
                    distinct=True,
                ),
            )
            .get(pk=tutor.pk)
        )
        return Response(CompanyTutorReadSerializer(annotated).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path=r"operational-tutors/(?P<tutor_id>\d+)/deactivate")
    def operational_tutor_deactivate(self, request, uuid=None, tutor_id=None, **kwargs):
        profile = self.get_object()
        tutor = get_object_or_404(CompanyTutor.objects.select_related("user"), pk=tutor_id, company=profile)
        fallback_assignments = deactivate_tutor_fallback(
            tutor,
            actor=request.user,
            reason="Tutor desativado.",
        )
        annotated = (
            CompanyTutor.objects.select_related("user", "default_location")
            .annotate(
                assigned_assignments_count=Count("user__internship_assignments_as_tutor", distinct=True),
                active_assignments_count=Count(
                    "user__internship_assignments_as_tutor",
                    filter=Q(user__internship_assignments_as_tutor__status__in=_ACTIVE_COMPANY_TUTOR_ASSIGNMENT_STATUSES),
                    distinct=True,
                ),
            )
            .get(pk=tutor.pk)
        )
        annotated.fallback_assignments_count = len(fallback_assignments)
        return Response(CompanyTutorReadSerializer(annotated).data)

    @action(detail=True, methods=["post"], url_path=r"operational-tutors/(?P<tutor_id>\d+)/activate")
    def operational_tutor_activate(self, request, uuid=None, tutor_id=None, **kwargs):
        profile = self.get_object()
        tutor = get_object_or_404(CompanyTutor.objects.select_related("user"), pk=tutor_id, company=profile)
        if not tutor.is_active:
            tutor.is_active = True
            tutor.save(update_fields=["is_active", "updated_at"])
            domain_audit.log("company_tutor_activated", actor=request.user, entity=profile, metadata={"tutor_id": tutor.id})
        annotated = (
            CompanyTutor.objects.select_related("user", "default_location")
            .annotate(
                assigned_assignments_count=Count("user__internship_assignments_as_tutor", distinct=True),
                active_assignments_count=Count(
                    "user__internship_assignments_as_tutor",
                    filter=Q(user__internship_assignments_as_tutor__status__in=_ACTIVE_COMPANY_TUTOR_ASSIGNMENT_STATUSES),
                    distinct=True,
                ),
            )
            .get(pk=tutor.pk)
        )
        return Response(CompanyTutorReadSerializer(annotated).data)

    @action(detail=True, methods=["patch"], url_path=r"operational-tutors/(?P<tutor_id>\d+)")
    def operational_tutor_update(self, request, uuid=None, tutor_id=None, **kwargs):
        profile = self.get_object()
        tutor = get_object_or_404(CompanyTutor.objects.select_related("user"), pk=tutor_id, company=profile)
        serializer = CompanyTutorUpdateSerializer(tutor, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        domain_audit.log(
            "company_tutor_updated",
            actor=request.user,
            entity=profile,
            metadata={"tutor_id": tutor.id, "fields": list(request.data.keys())},
        )
        annotated = (
            CompanyTutor.objects.select_related("user", "default_location")
            .annotate(
                assigned_assignments_count=Count("user__internship_assignments_as_tutor", distinct=True),
                active_assignments_count=Count(
                    "user__internship_assignments_as_tutor",
                    filter=Q(user__internship_assignments_as_tutor__status__in=_ACTIVE_COMPANY_TUTOR_ASSIGNMENT_STATUSES),
                    distinct=True,
                ),
            )
            .get(pk=tutor.pk)
        )
        return Response(CompanyTutorReadSerializer(annotated).data)

    @action(detail=True, methods=["get", "post"], url_path="operational-locations")
    def operational_locations(self, request, uuid=None, **kwargs):
        profile = self.get_object()
        qs = (
            CompanyLocation.objects.filter(company=profile)
            .annotate(
                tutors_count=Count("default_for_tutors", filter=Q(default_for_tutors__is_active=True), distinct=True),
                assignments_count=Count(
                    "internship_assignments",
                    filter=Q(internship_assignments__status__in=_ACTIVE_COMPANY_TUTOR_ASSIGNMENT_STATUSES),
                    distinct=True,
                ),
            )
            .order_by("-is_active", "name")
        )
        if request.method == "GET":
            return Response(CompanyLocationSerializer(qs, many=True).data)
        serializer = CompanyLocationSerializer(data=request.data, context={"company": profile})
        serializer.is_valid(raise_exception=True)
        location = serializer.save(company=profile)
        domain_audit.log("company_location_created", actor=request.user, entity=profile, metadata={"location_id": location.id})
        annotated = qs.get(pk=location.pk)
        return Response(CompanyLocationSerializer(annotated).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["patch"], url_path=r"operational-locations/(?P<location_id>\d+)")
    def operational_location_update(self, request, uuid=None, location_id=None, **kwargs):
        profile = self.get_object()
        location = get_object_or_404(CompanyLocation, pk=location_id, company=profile)
        serializer = CompanyLocationSerializer(location, data=request.data, partial=True, context={"company": profile})
        serializer.is_valid(raise_exception=True)
        location = serializer.save()
        domain_audit.log("company_location_updated", actor=request.user, entity=profile, metadata={"location_id": location.id})
        return Response(CompanyLocationSerializer(location).data)

    @action(detail=True, methods=["post"], url_path=r"operational-locations/(?P<location_id>\d+)/deactivate")
    def operational_location_deactivate(self, request, uuid=None, location_id=None, **kwargs):
        profile = self.get_object()
        location = get_object_or_404(CompanyLocation, pk=location_id, company=profile)
        active_tutors = location.default_for_tutors.filter(is_active=True).count()
        active_assignments = location.internship_assignments.filter(status__in=_ACTIVE_COMPANY_TUTOR_ASSIGNMENT_STATUSES).count()
        if active_tutors or active_assignments:
            raise ValidationError(
                {
                    "detail": "Não é possível desativar a unidade enquanto tiver tutores ou estágios ativos.",
                    "active_tutors_count": active_tutors,
                    "active_assignments_count": active_assignments,
                }
            )
        if location.is_active:
            location.is_active = False
            location.save(update_fields=["is_active", "updated_at"])
            domain_audit.log("company_location_deactivated", actor=request.user, entity=profile, metadata={"location_id": location.id})
        return Response(CompanyLocationSerializer(location).data)

    @action(detail=True, methods=["post"], url_path=r"operational-locations/(?P<location_id>\d+)/activate")
    def operational_location_activate(self, request, uuid=None, location_id=None, **kwargs):
        profile = self.get_object()
        location = get_object_or_404(CompanyLocation, pk=location_id, company=profile)
        if not location.is_active:
            location.is_active = True
            location.save(update_fields=["is_active", "updated_at"])
            domain_audit.log("company_location_activated", actor=request.user, entity=profile, metadata={"location_id": location.id})
        return Response(CompanyLocationSerializer(location).data)

    @action(detail=True, methods=["get"], url_path="operational-assignments")
    def operational_assignments(self, request, uuid=None, **kwargs):
        profile = self.get_object()
        qs = InternshipAssignment.objects.select_related(
            "internship",
            "internship__course",
            "company_tutor",
            "company_location",
            "enrollment",
            "enrollment__student_profile",
            "enrollment__student_profile__user",
        ).filter(
            internship__company=profile,
            status__in=_ACTIVE_COMPANY_TUTOR_ASSIGNMENT_STATUSES,
        )
        return Response(AssignmentSerializer(qs, many=True, context={"request": request}).data)

    @action(detail=True, methods=["get", "put", "patch"], url_path="courses")
    def courses(self, request, uuid=None, **kwargs):
        profile = self.get_object()
        school_year = None
        try:
            school_year = resolve_company_scope_school_year(request=request)
        except (ValidationError, DjangoValidationError) as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        if request.method == "GET":
            serializer = CompanyProfileSerializer(
                profile,
                context={**self.get_serializer_context(), "request": request, "effective_school_year": school_year},
            )
            return Response(serializer.data.get("courses", []))

        acting_context = get_request_acting_context(request, request.user)
        if acting_context != SUPER_DIRECTOR_CONTEXT and not request.user.is_superuser:
            raise PermissionDenied(
                "A autorização de cursos da empresa é responsabilidade da Supervisão Transversal."
            )

        payload = request.data.get("courses")
        if not isinstance(payload, list):
            return Response({"detail": "Lista de cursos inválida."}, status=status.HTTP_400_BAD_REQUEST)

        allowed_course_ids = user_policies.resolve_manageable_course_ids_for_actor(
            request.user,
            school_year=school_year.code if school_year else None,
            request=request,
        )
        scope_error = (
            "Curso fora do âmbito do super diretor."
            if acting_context == SUPER_DIRECTOR_CONTEXT
            else "Curso fora do âmbito do Diretor de Curso."
        )
        course_ids = []
        updates = []
        errors = {}

        for idx, entry in enumerate(payload):
            entry = entry or {}
            course_id = entry.get("course_id") or entry.get("id")
            if not course_id:
                errors[f"{idx}"] = "course_id obrigatório."
                continue
            try:
                course_id = int(course_id)
            except (TypeError, ValueError):
                errors[f"{idx}"] = "course_id inválido."
                continue
            if allowed_course_ids is not None and course_id not in allowed_course_ids:
                errors[f"{idx}"] = scope_error
                continue
            course = Course.objects.filter(id=course_id).first()
            if not course:
                errors[f"{idx}"] = "Curso inexistente."
                continue
            updates.append(
                {
                    "course": course,
                    "is_active": bool(entry.get("is_active", True)),
                    "notes": (entry.get("notes") or "").strip(),
                }
            )
            course_ids.append(course_id)

        if errors:
            return Response({"detail": "Erro na lista de cursos.", "errors": errors}, status=status.HTTP_400_BAD_REQUEST)

        if request.method == "PUT":
            current_active_course_ids = set(
                profile.company_course_scopes.filter(
                    school_year=school_year,
                    is_active=True,
                ).values_list("course_id", flat=True)
            )
            removed_course_ids = sorted(current_active_course_ids - set(course_ids))
            blocked_courses = _company_scope_removal_conflicts(
                company=profile,
                school_year=school_year,
                removed_course_ids=removed_course_ids,
            )
            if blocked_courses:
                return Response(
                    {
                        "detail": (
                            "A empresa não pode ser desassociada destes cursos porque tem estágios ou atribuições em curso: "
                            + ", ".join(blocked_courses)
                            + "."
                        ),
                        "code": "active_operations_block_scope_removal",
                        "blocked_courses": blocked_courses,
                    },
                    status=status.HTTP_409_CONFLICT,
                )

        write_company_course_scopes(
            company=profile,
            updates=updates,
            school_year=school_year,
            replace=request.method == "PUT",
        )

        serializer = CompanyProfileSerializer(
            profile,
            context={**self.get_serializer_context(), "request": request, "effective_school_year": school_year},
        )
        return Response(serializer.data.get("courses", []))


class InternshipOfferViewSet(CourseScopedQuerysetMixin, viewsets.ModelViewSet):
    queryset = InternshipOffer.objects.select_related("company", "reviewed_by", "company__user", "course", "school_year")
    serializer_class = InternshipOfferSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        acting_context = get_request_acting_context(self.request, user)
        effective_year = resolve_effective_school_year(self.request)
        if not user or not user.is_authenticated:
            return InternshipOffer.objects.none()
        if user.is_staff:
            queryset = self.queryset
        elif acting_context in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}:
            queryset = self.apply_course_scope(
                self.queryset,
                user,
                "course_id",
                school_year=effective_year.code,
            )
        elif user.role == "company":
            profile = getattr(user, "company_profile", None)
            if not profile:
                raise PermissionDenied("Company profile required.")
            queryset = self.queryset.filter(company=profile)
        elif user.role == "student":
            year = get_effective_school_year(self.request)
            enrollment = (
                StudentEnrollment.objects.select_related("course")
                .filter(student_profile__user=user, school_year=year)
                .first()
            )
            if not enrollment:
                return InternshipOffer.objects.none()
            queryset = self.queryset.filter(course_id=enrollment.course_id, status=InternshipOffer.STATUS_PUBLISHED)
        else:
            raise PermissionDenied("Not allowed.")
        queryset = _filter_by_explicit_school_year(queryset, school_year=effective_year)
        status_param = (self.request.query_params.get("status") or "").strip().lower()
        if status_param:
            if status_param == "pending":
                status_param = InternshipOffer.STATUS_PENDING
            allowed = {
                InternshipOffer.STATUS_DRAFT,
                InternshipOffer.STATUS_PENDING,
                InternshipOffer.STATUS_PUBLISHED,
                InternshipOffer.STATUS_CLOSED,
            }
            if status_param in allowed:
                queryset = queryset.filter(status=status_param)
        return queryset

    def get_permissions(self):
        if self.action in ["review"]:
            return [IsAuthenticated(), IsDirectorOrAdmin()]
        if self.action in ["create", "update", "partial_update", "destroy", "submit", "close"]:
            return [IsAuthenticated(), IsCompanyUser(), IsApprovedCompany(), IsOperationallyActiveCompany()]
        return [IsAuthenticated()]

    def perform_create(self, serializer):
        serializer.save()

    @action(detail=True, methods=["post"], url_path="submit")
    def submit(self, request, pk=None):
        offer = self.get_object()
        if offer.status != InternshipOffer.STATUS_DRAFT:
            raise ValidationError("Only draft offers can be submitted.")
        profile = offer.company
        if profile.status != CompanyProfile.STATUS_APPROVED:
            raise ValidationError("Company profile must be approved before submitting offers.")
        ensure_company_operational_activation(company=profile)
        with transaction.atomic():
            offer.status = InternshipOffer.STATUS_PENDING
            offer.rejection_reason = ""
            offer.save(update_fields=["status", "rejection_reason", "updated_at"])
        return Response(self.get_serializer(offer).data)

    @action(detail=True, methods=["patch"], url_path="review")
    def review(self, request, pk=None):
        serializer = InternshipOfferReviewSerializer(
            self.get_object(), data=request.data, partial=True, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        instance = serializer.save()
        return Response(self.get_serializer(instance).data)

    @action(detail=True, methods=["post"], url_path="close")
    def close(self, request, pk=None):
        offer = self.get_object()
        if offer.status != InternshipOffer.STATUS_PUBLISHED:
            raise ValidationError("Only published offers can be closed.")
        with transaction.atomic():
            offer.status = InternshipOffer.STATUS_CLOSED
            offer.save(update_fields=["status", "updated_at"])
        return Response(self.get_serializer(offer).data)


class InternshipPlacementViewSet(CourseScopedQuerysetMixin, viewsets.ModelViewSet):
    queryset = InternshipPlacement.objects.select_related(
        "student", "offer", "company", "created_by", "offer__company", "offer__company__user"
    )
    serializer_class = InternshipPlacementSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        effective_year = resolve_effective_school_year(self.request)
        user = self.request.user
        acting_context = get_request_acting_context(self.request, user)
        if not user or not user.is_authenticated:
            return InternshipPlacement.objects.none()
        if user.is_staff:
            qs = self.queryset
        elif acting_context in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}:
            scope_entries = get_course_scope_entries_for_context(
                user,
                acting_context,
                school_year=effective_year.code,
            )
            if scope_entries is not None and not scope_entries:
                return self.queryset.none()
            scoped_enrollment = StudentEnrollment.objects.filter(
                student_profile__user_id=OuterRef("student_id"),
                school_year__code=effective_year.code,
                course_id=OuterRef("offer__course_id"),
            )
            scoped_enrollment = filter_queryset_by_course_scope_entries(
                scoped_enrollment,
                scope_entries,
                require_class_scope=(acting_context == DIRECTOR_CONTEXT),
            )
            qs = self.queryset.filter(Exists(scoped_enrollment))
        elif user.role == "student":
            qs = self.queryset.filter(student=user)
        elif user.role == "company":
            qs = self.queryset.filter(company__user=user)
        else:
            raise PermissionDenied("Not allowed.")
        qs = qs.filter(academic_year=effective_year.code)
        return qs

    def get_permissions(self):
        if self.action in ["create", "update", "partial_update", "destroy"]:
            return [IsAuthenticated(), CanManageAssignments()]
        if self.action in ["list", "retrieve"] and getattr(self.request.user, "role", None) == "company":
            return [IsAuthenticated(), ReadOnly()]
        return [IsAuthenticated()]

    def get_serializer_class(self):
        if self.action in ["update", "partial_update"]:
            return InternshipPlacementUpdateSerializer
        return InternshipPlacementSerializer

    def perform_create(self, serializer):
        start_date = serializer.validated_data.get("start_date")
        serializer.save(
            created_by=self.request.user,
            academic_year=serializer.validated_data.get("academic_year") or infer_academic_year(start_date),
        )


class SuperDirectorInternshipDetailView(CourseScopedQuerysetMixin, APIView):
    """Read-only proposal detail for the transversal supervision area."""

    permission_classes = [IsAuthenticated, IsSuperDirector]

    def get(self, request, internship_id):
        effective_year = resolve_effective_school_year(request)
        queryset = Internship.objects.select_related(
            "company",
            "company__user",
            "created_by",
            "updated_by",
            "course",
            "school_year",
        ).prefetch_related("schedule_days", "final_planning_revisions").annotate(
            occupied_slots_count=Count(
                "assignments",
                filter=Q(assignments__status__in=InternshipAssignment.SLOT_OCCUPYING_STATUSES),
            )
        )
        if not request.user.is_staff:
            queryset = self.apply_course_scope(
                queryset,
                request.user,
                "course_id",
                school_year=effective_year.code,
            )
        queryset = _filter_by_explicit_school_year(queryset, school_year=effective_year)
        internship = get_object_or_404(queryset, pk=internship_id)
        return Response(InternshipSerializer(internship, context={"request": request}).data)


class InternshipViewSet(CourseScopedQuerysetMixin, viewsets.ModelViewSet):
    queryset = Internship.objects.select_related(
        "company",
        "company__user",
        "created_by",
        "updated_by",
        "course",
        "school_year",
    ).prefetch_related("schedule_days").annotate(
        occupied_slots_count=Count(
            "assignments",
            filter=Q(assignments__status__in=InternshipAssignment.SLOT_OCCUPYING_STATUSES),
        )
    )
    serializer_class = InternshipSerializer
    permission_classes = [IsAuthenticated]

    def _company_profile_for_proposal_actor(self, *, require_active_tutor=True):
        user = self.request.user
        if not user or not user.is_authenticated:
            raise PermissionDenied("Not allowed.")
        if user.role == "company":
            profile = getattr(user, "company_profile", None)
            if not profile:
                raise PermissionDenied("Company profile required.")
            return profile
        if user.role == "company_tutor":
            try:
                tutor_profile = user.company_tutor
            except CompanyTutor.DoesNotExist:
                raise PermissionDenied("Perfil de tutor não encontrado.")
            if require_active_tutor and not tutor_profile.is_active:
                raise PermissionDenied("Tutor inativo não pode gerir propostas.")
            return tutor_profile.company
        raise PermissionDenied("Not allowed.")

    def _ensure_proposal_company_can_write(self, company):
        if company.status != CompanyProfile.STATUS_APPROVED:
            raise PermissionDenied("Company profile must be approved to create internships.")
        try:
            ensure_company_operational_activation(company=company)
        except (DjangoValidationError, ValidationError) as exc:
            raise PermissionDenied(str(exc))

    def _ensure_can_mutate_internship(self, internship, *, allow_company_all=True):
        user = self.request.user
        company = self._company_profile_for_proposal_actor()
        if internship.company_id != company.id:
            raise PermissionDenied("Not allowed.")
        if user.role == "company_tutor" and internship.created_by_id != user.id:
            raise PermissionDenied("O tutor só pode gerir propostas que criou.")
        if user.role == "company" and not allow_company_all:
            raise PermissionDenied("Not allowed.")

    def _get_scoped_queryset(self, include_archived=False):
        effective_year = resolve_effective_school_year(self.request)
        user = self.request.user
        acting_context = get_request_acting_context(self.request, user)
        if not user or not user.is_authenticated:
            return Internship.objects.none()
        if user.is_staff:
            qs = self.queryset
        elif acting_context in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}:
            qs = self.apply_course_scope(
                self.queryset,
                user,
                "course_id",
                school_year=effective_year.code,
            )
        elif user.role == "company":
            profile = getattr(user, "company_profile", None)
            if not profile:
                raise PermissionDenied("Company profile required.")
            qs = self.queryset.filter(company=profile)
        elif user.role == "company_tutor":
            profile = self._company_profile_for_proposal_actor()
            qs = self.queryset.filter(company=profile)
        elif user.role == "student":
            qs = self.queryset.filter(assignments__enrollment__student_profile__user=user).distinct()
        else:
            raise PermissionDenied("Not allowed.")

        qs = _filter_by_explicit_school_year(qs, school_year=effective_year)

        if include_archived:
            return qs
        return self._apply_filters(qs)

    def _apply_filters(self, qs):
        if self.action == "list":
            year = get_effective_school_year(self.request)
            qs = _filter_by_explicit_school_year(qs, school_year=year)
            if getattr(self.request.user, "role", None) == "company_tutor":
                qs = qs.filter(
                    Q(source=Internship.SOURCE_COMPANY_CREATED)
                    | Q(source=Internship.SOURCE_COMPANY_TUTOR_CREATED, created_by=self.request.user)
                )
        archived_flag = (self.request.query_params.get("archived") or "").strip()
        if archived_flag == "1":
            qs = qs.filter(archived_at__isnull=False)
        else:
            qs = qs.filter(archived_at__isnull=True)

        status_param = (self.request.query_params.get("status") or "").strip().lower()
        if status_param:
            status_values = {choice[0] for choice in Internship.STATUS_CHOICES}
            if status_param in status_values:
                qs = qs.filter(status=status_param)
        available_param = (self.request.query_params.get("available") or "").strip()
        if available_param == "1":
            # Apenas propostas com vagas livres (vagas_disponiveis > 0).
            qs = qs.filter(occupied_slots_count__lt=F("slots"))
        origin_param = (self.request.query_params.get("origin") or "").strip().lower()
        if origin_param == "company":
            qs = qs.filter(source=Internship.SOURCE_COMPANY_CREATED)
        elif origin_param == "tutor":
            qs = qs.filter(source=Internship.SOURCE_COMPANY_TUTOR_CREATED)
            if getattr(self.request.user, "role", None) == "company_tutor":
                qs = qs.filter(created_by=self.request.user)
        search = (self.request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(title__icontains=search)
                | Q(description__icontains=search)
                | Q(location__icontains=search)
                | Q(course__name__icontains=search)
                | Q(course__code__icontains=search)
            )
        return qs

    def get_queryset(self):
        return self._get_scoped_queryset(include_archived=False)

    def _get_object_allow_archived(self, pk):
        return get_object_or_404(self._get_scoped_queryset(include_archived=True), pk=pk)

    def get_permissions(self):
        if self.action in ["create", "update", "partial_update", "submit", "tutor_context"]:
            return [IsAuthenticated()]
        if self.action in ["destroy", "duplicate", "restore", "hard_delete"]:
            return [IsAuthenticated(), IsCompanyUser(), IsApprovedCompany(), IsOperationallyActiveCompany()]
        if self.action in ["approve", "reject", "assign", "complete", "finalize_schedule"]:
            return [IsAuthenticated(), CanManageAssignments()]
        return [IsAuthenticated()]

    def get_serializer_class(self):
        if self.action in ["create", "update", "partial_update"]:
            return InternshipCreateUpdateSerializer
        return InternshipSerializer

    def retrieve(self, request, *args, **kwargs):
        instance = self._get_object_allow_archived(kwargs.get("pk"))
        serializer = self.get_serializer(instance)
        return Response(serializer.data)

    def create(self, request, *args, **kwargs):
        if "required_total_minutes" in request.data:
            raise ValidationError({"required_total_minutes": "Campo reservado ao Diretor de Curso."})
        company = self._company_profile_for_proposal_actor()
        self._ensure_proposal_company_can_write(company)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        instance = serializer.instance
        if request.user.role == "company_tutor":
            self._notify_company_tutor_created_internship(instance, actor=request.user)
        output = InternshipSerializer(instance, context={"request": request})
        headers = self.get_success_headers(output.data)
        return Response(output.data, status=status.HTTP_201_CREATED, headers=headers)

    def perform_update(self, serializer):
        self._ensure_can_mutate_internship(serializer.instance)
        if serializer.instance.status != Internship.STATUS_DRAFT:
            raise PermissionDenied("Only draft internships can be edited.")
        serializer.save()

    def _notify_company_tutor_created_internship(self, internship, *, actor):
        company_user = getattr(internship.company, "user", None)
        if not company_user:
            return
        tutor_name = (actor.get_full_name() or "").strip() or actor.email
        create_notifications(
            recipients=[company_user],
            notification_type=NotificationType.PROPOSAL_CREATED,
            title="Proposta criada por tutor",
            message=f"O tutor {tutor_name} criou a proposta de estágio {internship.title}.",
            link=f"/company/internships/{internship.id}",
            actor=actor,
            send_email=False,
            dedupe_unread=False,
            metadata={
                "internship_id": str(internship.id),
                "company_id": internship.company_id,
                "created_by_id": actor.id,
                "created_by_role": getattr(actor, "role", ""),
            },
        )

    @action(detail=False, methods=["get"], url_path="tutor-context")
    def tutor_context(self, request):
        if getattr(request.user, "role", None) != "company_tutor":
            raise PermissionDenied("Not allowed.")
        company = self._company_profile_for_proposal_actor()
        year = get_effective_school_year(request)
        try:
            activation = get_company_school_year_activation_payload(company=company, school_year=year)
            active = bool(activation.get("is_active"))
            active_year_code = activation.get("school_year") or ""
        except Exception:
            active = False
            active_year_code = ""
        courses = [
            item
            for item in get_company_course_entries(company=company, school_year=year)
            if item.get("is_active")
        ]
        can_submit = (
            company.status == CompanyProfile.STATUS_APPROVED
            and active
            and bool(courses)
            and request.user.company_tutor.is_active
        )
        return Response(
            {
                "company_id": company.id,
                "company_uuid": str(company.uuid),
                "company_name": company.trade_name or company.legal_name,
                "company_status": company.status,
                "active_in_active_school_year": active,
                "active_school_year_code": active_year_code,
                "can_submit_offers": can_submit,
                "courses": courses,
            }
        )

    @action(detail=True, methods=["post"], url_path="submit")
    def submit(self, request, pk=None):
        internship = self._get_object_allow_archived(pk)
        self._ensure_can_mutate_internship(internship)
        if internship.archived_at:
            raise ConflictError("Archived internships cannot be submitted.")
        with transaction.atomic():
            # TODO: if proposal audit needs to distinguish author from submitter,
            # add explicit submitted_by/submitted_at fields in a future migration.
            try:
                internship.mark_submitted(request.user)
            except ValueError as exc:
                raise ConflictError(str(exc))
            internship.save()
        return Response(InternshipSerializer(internship, context={"request": request}).data)

    @action(detail=True, methods=["post"], url_path="approve")
    def approve(self, request, pk=None):
        internship = self._get_object_allow_archived(pk)
        if internship.archived_at:
            raise ConflictError("Archived internships cannot be approved.")
        serializer = InternshipReviewSerializer(data={"status": "approved"})
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            try:
                internship.mark_approved(request.user)
            except ValueError as exc:
                raise ConflictError(str(exc))
            internship.save()
        return Response(InternshipSerializer(internship, context={"request": request}).data)

    @action(detail=True, methods=["post"], url_path="reject")
    def reject(self, request, pk=None):
        payload = {"status": "rejected", **request.data}
        serializer = InternshipReviewSerializer(data=payload)
        serializer.is_valid(raise_exception=True)
        internship = self._get_object_allow_archived(pk)
        if internship.archived_at:
            raise ConflictError("Archived internships cannot be rejected.")
        reason = serializer.validated_data.get("rejection_reason")
        with transaction.atomic():
            try:
                internship.mark_rejected(request.user, reason)
            except ValueError as exc:
                raise ConflictError(str(exc))
            internship.save()
        return Response(InternshipSerializer(internship, context={"request": request}).data)

    @action(detail=True, methods=["post"], url_path="assign")
    def assign(self, request, pk=None):
        serializer = InternshipAssignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        student = serializer.validated_data["student"]
        company_tutor = serializer.validated_data.get("company_tutor")
        note = serializer.validated_data.get("note")

        with transaction.atomic():
            internship = get_object_or_404(Internship.objects.select_for_update(), pk=pk)
            assignment_year = (
                internship.school_year.code
                if internship.school_year_id
                else infer_academic_year(
                    internship.final_start_date
                    or internship.planned_start_date
                    or internship.start_date
                    or internship.suggested_start_date
                )
            )
            enrollment = get_or_create_enrollment_for_student_year(
                student,
                assignment_year,
                default_course=internship.course,
            )
            assignment = _create_assignment_record(
                actor=request.user,
                internship=internship,
                enrollment=enrollment,
                note=note or "",
            )
            if company_tutor:
                assignment = assign_assignment_tutor(
                    assignment,
                    tutor=company_tutor,
                    actor=request.user,
                    reason="Atribuição inicial pelo diretor",
                )
        return Response(AssignmentSerializer(assignment, context={"request": request}).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="complete")
    def complete(self, request, pk=None):
        internship = self._get_object_allow_archived(pk)
        if internship.archived_at:
            raise ConflictError("Archived internships cannot be completed.")
        with transaction.atomic():
            try:
                internship.mark_completed(request.user)
            except ValueError as exc:
                raise ConflictError(str(exc))
            internship.save()
        return Response(InternshipSerializer(internship, context={"request": request}).data)

    @action(detail=True, methods=["post", "patch"], url_path="finalize_schedule")
    def finalize_schedule(self, request, pk=None):
        internship = self._get_object_allow_archived(pk)
        if internship.archived_at:
            raise ConflictError("Archived internships cannot be finalized.")
        if internship.status in [Internship.STATUS_REJECTED, Internship.STATUS_CANCELLED]:
            raise ConflictError("Internship cannot be finalized in the current status.")
        serializer = InternshipFinalizeSerializer(data=request.data, context={"internship": internship})
        if not serializer.is_valid():
            errors = serializer.errors
            non_field_errors = errors.get("non_field_errors")
            if (
                isinstance(non_field_errors, list)
                and len(non_field_errors) == 1
                and isinstance(non_field_errors[0], dict)
            ):
                flat_errors = dict(non_field_errors[0])
                for key, value in errors.items():
                    if key != "non_field_errors":
                        flat_errors[key] = value
                raise ValidationError(flat_errors)
            raise ValidationError(errors)
        explicit_edit = bool(serializer.validated_data.pop("explicit_edit", False))
        reason = (serializer.validated_data.pop("reason", "") or "").strip()
        retroactive_correction = bool(serializer.validated_data.pop("retroactive_correction", False))
        retroactive_until = serializer.validated_data.pop("retroactive_regularization_until", None)
        if retroactive_correction and getattr(request.user, "role", None) not in {"director", "super_director"}:
            raise PermissionDenied(
                "Apenas o diretor de curso ou o super diretor podem efetuar correções retroativas da data de início."
            )
        planning_data = dict(serializer.validated_data)
        current_signature = build_final_planning_signature(internship=internship)
        next_signature = build_final_planning_signature(internship=internship, overrides=planning_data)
        planning_changed = current_signature != next_signature
        if planning_changed and internship_has_real_daily_log_execution(internship=internship):
            # Normal planning edits stay blocked once real daily-log entries
            # exist. A retroactive correction is the single exception: it may
            # only pull the start date earlier while keeping the rest of the
            # final planning identical, so existing entries are never excluded
            # nor have their schedule changed underneath them.
            if not retroactive_correction:
                raise ValidationError(
                    {
                        "detail": "Já existem registos diários neste estágio. Não é possível alterar automaticamente o planeamento final nesta fase.",
                    }
                )
            if current_signature[1:] != next_signature[1:]:
                raise ValidationError(
                    {
                        "detail": "Com sumários já registados, a correção retroativa só pode recuar a data de início, mantendo o restante planeamento final (horário, dias da semana e data de fim) inalterado.",
                    }
                )
            old_start = current_signature[0]
            new_start = next_signature[0]
            if not (old_start and new_start and new_start < old_start):
                raise ValidationError(
                    {
                        "final_start_date": "Com sumários já registados, a correção retroativa só permite recuar a data de início.",
                    }
                )
        was_locked = bool(internship.final_planning_locked)
        if was_locked and planning_changed:
            if not explicit_edit:
                raise ValidationError(
                    {
                        "detail": "O planeamento final está bloqueado. Confirme a edição explícita para alterar.",
                        "explicit_edit": "Obrigatório para alterar planeamento final aprovado.",
                    }
                )
            if not reason:
                raise ValidationError(
                    {
                        "detail": "Indique o motivo da alteração ao planeamento final aprovado.",
                        "reason": "O motivo da alteração é obrigatório.",
                    }
                )

        with transaction.atomic():
            previous_snapshot = build_final_planning_snapshot(internship=internship)
            final_days = planning_data.pop("final_days", None)
            for field, value in planning_data.items():
                setattr(internship, field, value)
            now = timezone.now()
            if not internship.final_planning_approved_at:
                internship.final_planning_approved_at = now
                internship.final_planning_approved_by = request.user
            if planning_changed and was_locked:
                internship.final_planning_last_changed_at = now
                internship.final_planning_last_changed_by = request.user
            internship.final_planning_locked = True
            internship.finalized_by = request.user
            internship.finalized_at = now
            internship.updated_by = request.user
            internship.save()
            if final_days is not None:
                from ..utils.schedule import replace_internship_schedule_days

                replace_internship_schedule_days(internship, "final", final_days)
            if planning_changed and (retroactive_correction or (was_locked and explicit_edit)):
                new_snapshot = build_final_planning_snapshot(internship=internship)
                revision_number = (
                    FinalPlanningRevision.objects.filter(internship=internship).count() + 1
                )
                FinalPlanningRevision.objects.create(
                    internship=internship,
                    changed_by=request.user,
                    changed_at=now,
                    reason=reason,
                    previous_values=previous_snapshot,
                    new_values=new_snapshot,
                    revision_number=revision_number,
                )
            if planning_changed:
                generate_expected_days_for_internship_assignments(
                    internship,
                    refresh=True,
                    retroactive_until=retroactive_until if retroactive_correction else None,
                    retroactive_reason=reason if retroactive_correction else "",
                )
                if retroactive_correction:
                    from ..services.expected_day_reconciliation import (
                        reconcile_expected_days_for_internship,
                    )

                    reconcile_expected_days_for_internship(internship)
        return Response(InternshipSerializer(internship, context={"request": request}).data)

    @action(detail=True, methods=["get"], url_path="timesheets")
    def timesheets(self, request, pk=None):
        internship = self._get_object_allow_archived(pk)
        acting_context = get_request_acting_context(request, request.user)
        if not (request.user.is_staff or acting_context in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}):
            raise PermissionDenied("Not allowed.")
        entries = TimesheetEntry.objects.filter(internship=internship).order_by("-date")
        return Response(TimesheetEntrySerializer(entries, many=True).data)

    @action(detail=True, methods=["post"], url_path="archive")
    def archive(self, request, pk=None):
        internship = self._get_object_allow_archived(pk)
        user = request.user
        acting_context = get_request_acting_context(request, user)
        if user.is_staff or acting_context in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}:
            pass
        elif user.role == "company":
            if internship.company.user_id != user.id:
                raise PermissionDenied("Not allowed.")
            if internship.status != Internship.STATUS_DRAFT:
                raise PermissionDenied("Only draft internships can be archived by the company.")
        else:
            raise PermissionDenied("Not allowed.")

        if not internship.archived_at:
            internship.archived_at = timezone.now()
            internship.updated_by = user
            internship.save(update_fields=["archived_at", "updated_by"])
        return Response(InternshipSerializer(internship, context={"request": request}).data)

    @action(detail=True, methods=["post"], url_path="duplicate")
    def duplicate(self, request, pk=None):
        internship = self._get_object_allow_archived(pk)
        user = request.user
        # Defense-in-depth: the outer ``IsCompanyUser`` already gates by role,
        # but this body keeps internship duplication strictly institutional.
        # A future widening of the outer permission (e.g. to accept tutors)
        # must not silently grant duplication; the explicit check below
        # preserves the original intent.
        if not policy_is_company(user) or internship.company.user_id != user.id:
            raise PermissionDenied("Not allowed.")

        new_internship = Internship.objects.create(
            company=internship.company,
            course=internship.course,
            school_year=internship.school_year,
            title=internship.title,
            description=internship.description,
            location=internship.location,
            start_date=internship.start_date,
            end_date=internship.end_date,
            schedule=internship.schedule,
            required_skills=internship.required_skills,
            slots=internship.slots,
            status=Internship.STATUS_DRAFT,
            submitted_at=None,
            reviewed_at=None,
            approved_at=None,
            rejected_at=None,
            activated_at=None,
            completed_at=None,
            archived_at=None,
            rejection_reason="",
            course_review_required=internship.course_review_required,
            created_by=user,
            updated_by=user,
        )
        return Response(InternshipSerializer(new_internship, context={"request": request}).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="restore")
    def restore(self, request, pk=None):
        internship = self._get_object_allow_archived(pk)
        user = request.user
        # Defense-in-depth, mirroring ``duplicate`` above: restoring an
        # internship is strictly institutional. Keep the explicit role guard
        # so a future widening of the outer permission cannot leak this
        # action to tutors or other company-side identities.
        if not policy_is_company(user) or internship.company.user_id != user.id:
            raise PermissionDenied("Not allowed.")
        if not internship.archived_at:
            raise ConflictError("Only archived internships can be restored.")
        internship.archived_at = None
        internship.status = Internship.STATUS_DRAFT
        internship.submitted_at = None
        internship.reviewed_at = None
        internship.approved_at = None
        internship.rejected_at = None
        internship.activated_at = None
        internship.completed_at = None
        internship.rejection_reason = ""
        internship.updated_by = user
        internship.save()
        return Response(InternshipSerializer(internship, context={"request": request}).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"], url_path="hard-delete")
    def hard_delete(self, request, pk=None):
        internship = self._get_object_allow_archived(pk)
        user = request.user
        acting_context = get_request_acting_context(request, user)
        if user.is_staff or acting_context in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}:
            pass
        elif user.role == "company":
            if internship.company.user_id != user.id:
                raise PermissionDenied("Not allowed.")
            if not internship.archived_at and internship.status != Internship.STATUS_DRAFT:
                raise PermissionDenied("Only draft or archived internships can be deleted.")
        else:
            raise PermissionDenied("Not allowed.")

        internship.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["post"], url_path="unarchive")
    def unarchive(self, request, pk=None):
        internship = self._get_object_allow_archived(pk)
        user = request.user
        acting_context = get_request_acting_context(request, user)
        if not (user.is_staff or acting_context in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}):
            raise PermissionDenied("Not allowed.")
        if internship.archived_at:
            internship.archived_at = None
            internship.updated_by = user
            internship.save(update_fields=["archived_at", "updated_by"])
        return Response(InternshipSerializer(internship, context={"request": request}).data)

    def destroy(self, request, *args, **kwargs):
        internship = self._get_object_allow_archived(kwargs.get("pk"))
        user = request.user
        acting_context = get_request_acting_context(request, user)
        if user.is_staff or acting_context in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}:
            pass
        elif user.role == "company":
            if internship.company.user_id != user.id:
                raise PermissionDenied("Not allowed.")
            if internship.status != Internship.STATUS_DRAFT:
                raise PermissionDenied("Only draft internships can be archived by the company.")
        else:
            raise PermissionDenied("Not allowed.")

        if not internship.archived_at:
            internship.archived_at = timezone.now()
            internship.updated_by = user
            internship.save(update_fields=["archived_at", "updated_by"])
        return Response(InternshipSerializer(internship, context={"request": request}).data)


class CandidateApplicationViewSet(CourseScopedQuerysetMixin, viewsets.ModelViewSet):
    queryset = CandidateApplication.objects.select_related(
        "student",
        "student__student_profile",
        "student__student_profile__details",
        "internship_offer",
        "internship_offer__course",
        "internship_offer__company",
        "school_year",
    )
    serializer_class = CandidateApplicationSerializer
    permission_classes = [IsAuthenticated]

    def get_serializer_class(self):
        if self.action == "create":
            return CandidateApplicationCreateSerializer
        if self.action in ["partial_update", "update"]:
            return CandidateApplicationStatusSerializer
        return CandidateApplicationSerializer

    def get_permissions(self):
        if self.action == "create":
            return [IsAuthenticated(), IsStudentUser()]
        if self.action in ["partial_update", "update"]:
            return [IsAuthenticated()]
        return [IsAuthenticated()]

    def get_queryset(self):
        user = self.request.user
        acting_context = get_request_acting_context(self.request, user)
        effective_year = resolve_effective_school_year(self.request)
        scoped_year_code = effective_year.code

        if not user or not user.is_authenticated:
            return CandidateApplication.objects.none()
        if user.is_staff:
            qs = self.queryset
        elif acting_context in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}:
            scope_entries = get_course_scope_entries_for_context(
                user,
                acting_context,
                school_year=scoped_year_code,
            )
            if scope_entries is not None and not scope_entries:
                return self.queryset.none()
            scoped_enrollment = StudentEnrollment.objects.filter(
                student_profile__user_id=OuterRef("student_id"),
                school_year__code=scoped_year_code,
                course_id=OuterRef("internship_offer__course_id"),
            )
            scoped_enrollment = filter_queryset_by_course_scope_entries(
                scoped_enrollment,
                scope_entries,
                require_class_scope=(acting_context == DIRECTOR_CONTEXT),
            )
            qs = self.queryset.filter(Exists(scoped_enrollment))
        elif user.role == "student":
            qs = self.queryset.filter(student=user)
        else:
            raise PermissionDenied("Not allowed.")

        if scoped_year_code:
            qs = qs.filter(school_year__code=scoped_year_code)

        course_param = (self.request.query_params.get("course") or "").strip()
        if course_param:
            qs = qs.filter(internship_offer__course_id=course_param)

        offer_param = (self.request.query_params.get("internship_offer") or self.request.query_params.get("offer") or "").strip()
        if offer_param:
            qs = qs.filter(internship_offer_id=offer_param)

        student_param = (self.request.query_params.get("student") or "").strip()
        if student_param and (user.is_staff or acting_context in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}):
            qs = qs.filter(student_id=student_param)

        status_param = (self.request.query_params.get("status") or "").strip().lower()
        if status_param:
            valid = {choice[0] for choice in CandidateApplication.STATUS_CHOICES}
            if status_param in valid:
                qs = qs.filter(status=status_param)

        search = (self.request.query_params.get("search") or "").strip()
        if search and (user.is_staff or acting_context in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}):
            qs = qs.filter(
                Q(student__email__icontains=search)
                | Q(student__first_name__icontains=search)
                | Q(student__last_name__icontains=search)
                | Q(student__student_profile__details__full_name__icontains=search)
                | Q(student__student_profile__details__student_number__icontains=search)
            )
        assignment_qs = InternshipAssignment.objects.filter(
            internship_id=OuterRef("internship_offer_id"),
            enrollment__student_profile__user_id=OuterRef("student_id"),
            enrollment__school_year_id=OuterRef("school_year_id"),
        ).order_by("-proposed_at")
        qs = qs.annotate(
            assignment_id=Subquery(assignment_qs.values("id")[:1]),
            assignment_status=Subquery(assignment_qs.values("status")[:1]),
        )
        return qs.order_by("-created_at")

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        if _is_csv_export(request):
            serializer = self.get_serializer(queryset, many=True)
            rows = [
                [
                    item.get("student_name", ""),
                    item.get("student_email", ""),
                    item.get("student_number", ""),
                    item.get("internship_offer_title", ""),
                    item.get("company_name", ""),
                    item.get("course_name", ""),
                    item.get("school_year_code", ""),
                    item.get("status", ""),
                    item.get("assignment_status", ""),
                    item.get("created_at", ""),
                ]
                for item in serializer.data
            ]
            return _csv_response(
                filename="applications.csv",
                headers=[
                    "student_name",
                    "student_email",
                    "student_number",
                    "internship_title",
                    "company_name",
                    "course_name",
                    "school_year",
                    "application_status",
                    "assignment_status",
                    "created_at",
                ],
                rows=rows,
            )
        return super().list(request, *args, **kwargs)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        internship = serializer.validated_data["internship_offer"]
        year = get_effective_school_year(request)

        if internship.status != Internship.STATUS_APPROVED:
            raise ValidationError({"internship_offer": "A oferta tem de estar aprovada para aceitar manifestações de interesse."})

        profile = getattr(request.user, "student_profile", None)
        if not profile:
            raise ValidationError({"student": "Perfil de estudante não encontrado."})
        enrollment = (
            StudentEnrollment.objects.select_related("course", "school_year")
            .filter(student_profile=profile, school_year=year)
            .first()
        )
        if not enrollment:
            raise ValidationError({"school_year": "Sem matrícula anual para o ano letivo em contexto."})
        if enrollment.course_id != internship.course_id:
            raise PermissionDenied("A oferta está fora do curso do aluno no ano letivo em contexto.")

        application, created = CandidateApplication.objects.get_or_create(
            student=request.user,
            internship_offer=internship,
            school_year=year,
            defaults={"status": CandidateApplication.STATUS_APPLIED},
        )
        if not created:
            raise ConflictError("Já existe um interesse registado para esta oferta no ano letivo em contexto.")

        domain_audit.log(
            "proposal_received",
            actor=request.user,
            entity=application,
            metadata={"status": application.status},
        )
        _notify_application_submitted(application, actor=request.user)
        return Response(CandidateApplicationSerializer(application, context={"request": request}).data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        raise MethodNotAllowed("PUT")

    def partial_update(self, request, *args, **kwargs):
        application = self.get_object()
        serializer = self.get_serializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        new_status = serializer.validated_data["status"]

        allowed = {
            CandidateApplication.STATUS_APPLIED: {
                CandidateApplication.STATUS_SHORTLISTED,
                CandidateApplication.STATUS_REJECTED,
                CandidateApplication.STATUS_WITHDRAWN,
            },
            CandidateApplication.STATUS_SHORTLISTED: {
                CandidateApplication.STATUS_REJECTED,
            },
        }
        if new_status == application.status:
            return Response(CandidateApplicationSerializer(application, context={"request": request}).data)
        if new_status not in allowed.get(application.status, set()):
            raise ValidationError(f"Transição inválida de '{application.status}' para '{new_status}'.")

        if request.user.role == "student":
            if application.student_id != request.user.id:
                raise PermissionDenied("Sem permissões para este interesse.")
            if new_status != CandidateApplication.STATUS_WITHDRAWN:
                raise PermissionDenied("O estudante só pode retirar o próprio interesse.")
            if application.status != CandidateApplication.STATUS_APPLIED:
                raise ValidationError(f"Transição inválida de '{application.status}' para '{new_status}'.")
            assignment_exists = InternshipAssignment.objects.filter(
                internship_id=application.internship_offer_id,
                enrollment__student_profile__user_id=application.student_id,
                enrollment__school_year_id=application.school_year_id,
            ).exists()
            if assignment_exists:
                raise ValidationError(
                    "Não é possível retirar um interesse que já originou uma atribuição/proposta de estágio."
                )
        elif new_status == CandidateApplication.STATUS_WITHDRAWN:
            raise PermissionDenied("Apenas o estudante pode retirar o próprio interesse.")
        elif not request.user.is_staff and not user_policies.can_manage_course(
            request.user,
            application.internship_offer.course_id,
            school_year=application.school_year.code,
            request=request,
        ):
            raise PermissionDenied("Sem permissões para este interesse.")

        previous = application.status
        application.status = new_status
        application.save(update_fields=["status", "updated_at"])
        domain_audit.log(
            "proposal_status_changed",
            actor=request.user,
            entity=application,
            metadata={"from_status": previous, "to_status": new_status},
        )
        _notify_application_status(application, actor=request.user, new_status=new_status)
        return Response(CandidateApplicationSerializer(application, context={"request": request}).data)


class InternshipAssignmentViewSet(CourseScopedQuerysetMixin, viewsets.ModelViewSet):
    queryset = InternshipAssignment.objects.select_related(
        "internship",
        "internship__company",
        "internship__company__user",
        "enrollment",
        "enrollment__school_year",
        "enrollment__student_profile",
        "enrollment__student_profile__user",
        "proposed_by",
        "company_tutor",
        "company_location",
    )
    serializer_class = AssignmentSerializer
    permission_classes = [IsAuthenticated]

    def _is_object_keyed_request(self):
        lookup_kwarg = self.lookup_url_kwarg or self.lookup_field or "pk"
        return bool(self.kwargs.get(lookup_kwarg))

    def _resolve_effective_school_year_code(self):
        year = get_effective_school_year(self.request)
        return year.code

    def _resolve_effective_school_year(self):
        return get_effective_school_year(self.request)

    def _resolve_enrollment_for_assignment(self, *, student, internship, school_year):
        if getattr(student, "role", None) != "student":
            raise ValidationError({"student_id": "Student role required."})
        if not self.request.user.is_staff:
            user_policies.require_student_in_scope(
                student,
                self.request.user,
                school_year=school_year.code,
                request=self.request,
            )
            if not user_policies.can_manage_course(
                self.request.user,
                internship.course_id,
                school_year=school_year.code,
                request=self.request,
            ):
                raise PermissionDenied("Sem permissões para este estágio.")

        profile = getattr(student, "student_profile", None)
        if not profile:
            raise ValidationError({"student_id": "Perfil de estudante não encontrado."})

        enrollment = (
            StudentEnrollment.objects.select_related("school_year", "course", "student_profile", "student_profile__user")
            .filter(student_profile=profile, school_year=school_year)
            .first()
        )
        if not enrollment:
            raise ValidationError(
                {
                    "student_id": "O aluno não tem matrícula ativa no ano letivo em contexto.",
                    "school_year": school_year.code,
                }
            )
        if enrollment.course_id != internship.course_id:
            raise ValidationError(
                {
                    "student_id": "A matrícula do aluno não corresponde ao curso deste estágio no ano letivo em contexto.",
                }
            )
        if not self.request.user.is_staff:
            acting_context = get_request_acting_context(self.request, self.request.user)
            scope_entries = get_course_scope_entries_for_context(
                self.request.user,
                acting_context,
                school_year=school_year.code,
            )
            if (
                scope_entries is not None
                and not filter_queryset_by_course_scope_entries(
                    StudentEnrollment.objects.filter(pk=enrollment.pk),
                    scope_entries,
                    require_class_scope=(acting_context == DIRECTOR_CONTEXT),
                ).exists()
            ):
                raise PermissionDenied("Sem permissões para este aluno.")
        return enrollment

    def get_queryset(self):
        user = self.request.user
        acting_context = get_request_acting_context(self.request, user)
        effective_year = self._resolve_effective_school_year_code()
        if not user or not user.is_authenticated:
            return InternshipAssignment.objects.none()
        if user.is_staff:
            qs = self.queryset
        elif acting_context in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}:
            scope_entries = get_course_scope_entries_for_context(
                user,
                acting_context,
                school_year=effective_year,
            )
            if scope_entries is not None and not scope_entries:
                return self.queryset.none()
            qs = filter_queryset_by_course_scope_entries(
                self.queryset,
                scope_entries,
                course_field="enrollment__course_id",
                curricular_year_field="enrollment__curricular_year",
                class_group_ref_field="enrollment__class_group_ref_id",
                class_group_field="enrollment__class_group",
                require_class_scope=(acting_context == DIRECTOR_CONTEXT),
            )
        elif user.role == "student":
            qs = self.queryset.filter(enrollment__student_profile__user=user)
        elif user.role == "company":
            profile = getattr(user, "company_profile", None)
            if not profile:
                raise PermissionDenied("Company profile required.")
            qs = self.queryset.filter(internship__company=profile)
        else:
            raise PermissionDenied("Not allowed.")

        if effective_year:
            qs = qs.filter(enrollment__school_year__code=effective_year)

        status_param = (self.request.query_params.get("status") or "").strip().lower()
        if status_param:
            status_values = {choice[0] for choice in InternshipAssignment.STATUS_CHOICES}
            if status_param in status_values:
                qs = qs.filter(status=status_param)
        internship_param = (self.request.query_params.get("internship") or self.request.query_params.get("internship_id") or "").strip()
        if internship_param:
            qs = qs.filter(internship_id=internship_param)
        academic_year = (self.request.query_params.get("academic_year") or "").strip()
        if academic_year:
            qs = qs.filter(enrollment__school_year__code=academic_year)
        student_id = (self.request.query_params.get("student_id") or "").strip()
        if student_id and (
            user.is_staff
            or acting_context in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}
            or user.role == "staff_technician"
        ):
            qs = qs.filter(enrollment__student_profile__user_id=student_id)

        course = (self.request.query_params.get("course") or "").strip()
        if course:
            if course.isdigit():
                qs = qs.filter(internship__course_id=int(course))
            else:
                qs = qs.filter(
                    Q(internship__course__code__icontains=course)
                    | Q(internship__course__name__icontains=course)
                )

        company = (self.request.query_params.get("company") or "").strip()
        if company:
            if company.isdigit():
                qs = qs.filter(internship__company_id=int(company))
            else:
                qs = qs.filter(
                    Q(internship__company__uuid__iexact=company)
                    | Q(internship__company__legal_name__icontains=company)
                    | Q(internship__company__trade_name__icontains=company)
                    | Q(internship__company__company_email__icontains=company)
                )

        search = (self.request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(enrollment__student_profile__user__email__icontains=search)
                | Q(enrollment__student_profile__user__first_name__icontains=search)
                | Q(enrollment__student_profile__user__last_name__icontains=search)
                | Q(enrollment__student_profile__details__full_name__icontains=search)
                | Q(enrollment__student_profile__details__student_number__icontains=search)
                | Q(internship__title__icontains=search)
                | Q(internship__company__legal_name__icontains=search)
                | Q(internship__company__trade_name__icontains=search)
                | Q(internship__course__name__icontains=search)
                | Q(internship__course__code__icontains=search)
            )
        progress = (self.request.query_params.get("progress") or "").strip().lower()
        if progress in {"low", "near_complete"} and effective_year:
            progress_data = _classify_assignment_progress(qs, school_year_code=effective_year)
            if progress == "low":
                qs = qs.filter(id__in=progress_data["low_ids"])
            else:
                qs = qs.filter(id__in=progress_data["near_ids"])
        return qs

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        progress = (request.query_params.get("progress") or "").strip().lower()
        progress_by_id = {}
        if progress in {"low", "near_complete"}:
            school_year_code = self._resolve_effective_school_year_code()
            progress_by_id = _classify_assignment_progress(queryset, school_year_code=school_year_code)["payload_by_id"]
        if _is_csv_export(request):
            serializer = self.get_serializer(queryset, many=True)
            rows = []
            for item in serializer.data:
                progress_payload = progress_by_id.get(item.get("id"), {})
                rows.append(
                    [
                        item.get("student_full_name") or item.get("student_label") or "",
                        item.get("student_email", ""),
                        item.get("student_number", ""),
                        item.get("course_name", ""),
                        item.get("company_name", ""),
                        (item.get("internship") or {}).get("title", ""),
                        item.get("academic_year", ""),
                        item.get("status", ""),
                        progress_payload.get("approved_minutes", item.get("approved_minutes", "")),
                        progress_payload.get("required_minutes", item.get("required_minutes", "")),
                        item.get("proposed_at", ""),
                        item.get("responded_at", ""),
                    ]
                )
            return _csv_response(
                filename="assignments.csv",
                headers=[
                    "student_name",
                    "student_email",
                    "student_number",
                    "course_name",
                    "company_name",
                    "internship_title",
                    "school_year",
                    "assignment_status",
                    "approved_minutes",
                    "required_minutes",
                    "proposed_at",
                    "responded_at",
                ],
                rows=rows,
            )
        return super().list(request, *args, **kwargs)

    def get_permissions(self):
        if self.action in ["accept", "decline"]:
            return [IsAuthenticated(), IsStudentUser()]
        if self.action == "completion_checklist":
            return [IsAuthenticated()]
        if self.action in ["cancel", "create", "partial_update", "complete", "close_early"]:
            return [IsAuthenticated(), CanManageAssignments()]
        return [IsAuthenticated()]

    def get_serializer_class(self):
        if self.action == "create":
            return AssignmentWriteSerializer
        if self.action == "partial_update":
            return AssignmentStatusUpdateSerializer
        if self.action == "operational":
            return DirectorAssignmentOperationalDetailSerializer
        if self.action == "validate_final_evaluation":
            return DirectorFinalEvaluationValidateSerializer
        return AssignmentSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        application = serializer.validated_data.get("application")
        internship = serializer.validated_data["internship"]
        student = serializer.validated_data["student"]
        company_tutor = serializer.validated_data.get("company_tutor")
        note = serializer.validated_data.get("note")
        school_year = self._resolve_effective_school_year()

        with transaction.atomic():
            if application:
                application = get_object_or_404(
                    CandidateApplication.objects.select_related("internship_offer", "school_year", "student").select_for_update(),
                    pk=application.pk,
                )
                if application.status != CandidateApplication.STATUS_SHORTLISTED:
                    raise ValidationError(
                        {
                            "application_id": (
                                "O interesse tem de estar em shortlist, selecionado para proposta, "
                                "antes de criar a atribuição."
                            )
                        }
                    )
                if application.school_year_id != school_year.id:
                    raise ValidationError({"application_id": "O interesse não pertence ao ano letivo em contexto."})
                internship = application.internship_offer
                student = application.student
            internship = get_object_or_404(
                Internship.objects.select_related("course", "company").select_for_update(),
                pk=internship.pk,
            )
            enrollment = self._resolve_enrollment_for_assignment(
                student=student,
                internship=internship,
                school_year=school_year,
            )
            assignment = _create_assignment_record(
                actor=request.user,
                internship=internship,
                enrollment=enrollment,
                note=note or "",
            )
            if company_tutor:
                assignment = assign_assignment_tutor(
                    assignment,
                    tutor=company_tutor,
                    actor=request.user,
                    reason="Atribuição inicial pelo diretor",
                )
            if application:
                domain_audit.log(
                    "proposal_created_from_interest",
                    actor=request.user,
                    entity=assignment,
                    metadata={"application_id": application.id, "application_status": application.status},
                )

        output = AssignmentSerializer(assignment, context={"request": request})
        _notify_assignment_created(assignment, actor=request.user)
        return Response(output.data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        raise MethodNotAllowed("PUT")

    def partial_update(self, request, *args, **kwargs):
        assignment = self.get_object()
        serializer = self.get_serializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)

        new_status = serializer.validated_data.get("status")
        note = serializer.validated_data.get("note")
        current_status = assignment.status
        if (
            current_status == InternshipAssignment.STATUS_INTERRUPTION_REQUESTED
            and new_status in {InternshipAssignment.STATUS_ACCEPTED, InternshipAssignment.STATUS_INTERRUPTED}
            and not request.user.is_staff
            and get_request_acting_context(request, request.user) != DIRECTOR_CONTEXT
        ):
            raise PermissionDenied("Só o diretor de curso pode decidir pedidos de interrupção.")
        with transaction.atomic():
            locked = get_object_or_404(InternshipAssignment.objects.select_for_update(), pk=assignment.pk)
            assignment = _transition_assignment_status(
                assignment=locked,
                actor=request.user,
                target_status=new_status,
                note=note,
            )
        if current_status == InternshipAssignment.STATUS_INTERRUPTION_REQUESTED and new_status == InternshipAssignment.STATUS_ACCEPTED:
            _notify_assignment_interruption_rejected(assignment, actor=request.user)
        else:
            _notify_assignment_status(assignment, actor=request.user, target_status=new_status)
        if assignment.assignment_operational_state == InternshipAssignment.OPERATIONAL_NEEDS_REASSIGNMENT:
            notify_assignment_needs_reassignment(assignment, actor=request.user)
        return Response(AssignmentSerializer(assignment, context={"request": request}).data)

    def destroy(self, request, *args, **kwargs):
        raise MethodNotAllowed("DELETE")

    @action(detail=True, methods=["post"], url_path="complete")
    def complete(self, request, pk=None):
        assignment = self.get_object()

        with transaction.atomic():
            locked = get_object_or_404(InternshipAssignment.objects.select_for_update(), pk=assignment.pk)
            assignment = _complete_assignment_minimally(assignment=locked, actor=request.user)

        _notify_assignment_status(assignment, actor=request.user, target_status=InternshipAssignment.STATUS_COMPLETED)
        return Response(AssignmentSerializer(assignment, context={"request": request}).data)

    @action(detail=True, methods=["post"], url_path="close-early")
    def close_early(self, request, pk=None):
        assignment = self.get_object()
        serializer = AssignmentCloseEarlySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            locked = get_object_or_404(InternshipAssignment.objects.select_for_update(), pk=assignment.pk)
            assignment = _close_assignment_early(
                assignment=locked,
                actor=request.user,
                reason=serializer.validated_data["reason"],
            )

        _notify_assignment_status(assignment, actor=request.user, target_status=InternshipAssignment.STATUS_CLOSED_EARLY)
        return Response(AssignmentSerializer(assignment, context={"request": request}).data)

    def _resolve_company_tutor_for_assignment(self, *, assignment, value):
        try:
            tutor_id = int(value)
        except (TypeError, ValueError):
            raise ValidationError({"company_tutor": "Identificador de tutor inválido."})
        try:
            return CompanyTutor.objects.select_related("user", "company").get(pk=tutor_id)
        except CompanyTutor.DoesNotExist:
            raise ValidationError({"company_tutor": "Tutor não encontrado."})

    def _ensure_can_manage_assignment_tutor(self, assignment):
        if not can_manage_assignment_tutor(self.request.user, assignment, request=self.request):
            raise PermissionDenied("Sem permissões para gerir o tutor deste estágio.")
        company = getattr(getattr(assignment, "internship", None), "company", None)
        if not getattr(company, "uses_tutors", False):
            raise ValidationError(
                {
                    "detail": (
                        "A empresa não tem o modo de tutores ativo. Ative-o antes de atribuir tutores."
                    )
                }
            )

    @action(detail=True, methods=["post"], url_path="assign-tutor")
    def assign_tutor(self, request, pk=None):
        assignment = self.get_object()
        self._ensure_can_manage_assignment_tutor(assignment)
        value = (request.data or {}).get("company_tutor")
        if value in (None, ""):
            raise ValidationError({"company_tutor": "Tutor obrigatório."})
        tutor = self._resolve_company_tutor_for_assignment(assignment=assignment, value=value)
        assignment = assign_assignment_tutor(
            assignment,
            tutor=tutor,
            actor=request.user,
            reason=(request.data or {}).get("reason") or "",
            note=(request.data or {}).get("note") or "",
        )
        return Response(AssignmentSerializer(assignment, context={"request": request}).data)

    @action(detail=True, methods=["post"], url_path="remove-tutor")
    def remove_tutor(self, request, pk=None):
        assignment = self.get_object()
        self._ensure_can_manage_assignment_tutor(assignment)
        if assignment.company_tutor is None:
            return Response(AssignmentSerializer(assignment, context={"request": request}).data)
        reason = ((request.data or {}).get("reason") or "").strip()
        if not reason:
            raise ValidationError({"reason": "Motivo obrigatório para remover o tutor."})
        assignment = remove_assignment_tutor(
            assignment,
            actor=request.user,
            reason=reason,
            note=(request.data or {}).get("note") or "",
        )
        return Response(AssignmentSerializer(assignment, context={"request": request}).data)

    @action(detail=True, methods=["get"], url_path="completion-checklist")
    def completion_checklist(self, request, pk=None):
        assignment = self.get_object()
        if getattr(request.user, "role", None) == "company":
            raise PermissionDenied("Sem permissões para consultar esta checklist.")
        payload = build_assignment_completion_checklist(assignment)
        return Response(payload)

    @action(detail=True, methods=["post"], url_path="accept")
    def accept(self, request, pk=None):
        serializer = AssignmentActionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            locked_qs = InternshipAssignment.objects.select_for_update()
            assignment = get_object_or_404(locked_qs, pk=pk)
            assignment_student = assignment.enrollment.student_profile.user
            if assignment_student != request.user:
                raise PermissionDenied("Only the assigned student can accept.")
            assignment = _transition_assignment_status(
                assignment=assignment,
                actor=request.user,
                target_status=InternshipAssignment.STATUS_ACCEPTED,
                note=serializer.validated_data.get("note"),
            )
        _notify_assignment_status(assignment, actor=request.user, target_status=InternshipAssignment.STATUS_ACCEPTED)
        if assignment.assignment_operational_state == InternshipAssignment.OPERATIONAL_NEEDS_REASSIGNMENT:
            notify_assignment_needs_reassignment(assignment, actor=request.user)
        return Response(AssignmentSerializer(assignment, context={"request": request}).data)

    @action(detail=True, methods=["post"], url_path="decline")
    def decline(self, request, pk=None):
        serializer = AssignmentActionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            assignment = get_object_or_404(InternshipAssignment.objects.select_for_update(), pk=pk)
            if assignment.enrollment.student_profile.user != request.user:
                raise PermissionDenied("Only the assigned student can decline.")
            previous_status = assignment.status
            assignment = _transition_assignment_status(
                assignment=assignment,
                actor=request.user,
                target_status=InternshipAssignment.STATUS_DECLINED,
                note=serializer.validated_data.get("note"),
            )
        if previous_status != InternshipAssignment.STATUS_DECLINED:
            _notify_assignment_status(assignment, actor=request.user, target_status=InternshipAssignment.STATUS_DECLINED)
        return Response(AssignmentSerializer(assignment, context={"request": request}).data)

    def operational(self, request, pk=None):
        _require_director_operational_context(request)
        assignment = get_object_or_404(
            _director_daily_log_assignments_queryset(
                request,
                is_object_request=True,
            ),
            pk=pk,
        )
        reconcile_expected_days_for_assignment(assignment)
        assignment = get_object_or_404(
            _director_daily_log_assignments_queryset(
                request,
                is_object_request=True,
            )
            .prefetch_related(
                Prefetch(
                    "expected_log_days",
                    queryset=_expected_days_with_exception_queryset(),
                )
            ),
            pk=pk,
        )
        serializer = self.get_serializer(assignment, context={"request": request})
        return Response(serializer.data)

    def director_final_evaluation(self, request, pk=None):
        _require_director_operational_context(request)
        assignment = get_object_or_404(
            _director_daily_log_assignments_queryset(
                request,
                is_object_request=True,
            ),
            pk=pk,
        )
        evaluation = get_object_or_404(
            InternshipFinalEvaluation.objects.select_related("assignment", "reviewed_by"),
            assignment=assignment,
        )
        return Response(CompanyFinalEvaluationSerializer(evaluation, context={"request": request}).data)

    def validate_final_evaluation(self, request, pk=None):
        _require_director_operational_context(request)
        assignment = get_object_or_404(
            _director_daily_log_assignments_queryset(
                request,
                is_object_request=True,
            ),
            pk=pk,
        )
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            evaluation = validate_director_final_evaluation(
                assignment=assignment,
                actor=request.user,
            )
        except ValueError as exc:
            raise ConflictError(str(exc))

        return Response(CompanyFinalEvaluationSerializer(evaluation, context={"request": request}).data)


class StudentDailyLogMeView(APIView):
    permission_classes = [IsAuthenticated, IsStudentUser]

    def get(self, request, *args, **kwargs):
        daily_log = (
            InternshipDailyLog.objects.select_related(
                "assignment",
                "assignment__internship",
                "assignment__internship__company",
                "assignment__internship__company__user",
            )
            .prefetch_related("entries", "entries__evidence_files")
            .filter(student=request.user)
            .order_by("-updated_at")
            .first()
        )
        if not daily_log:
            return Response(
                {
                    "code": "student_assignment_pending",
                    "title": "A aguardar colocação em estágio",
                    "detail": (
                        "O seu registo foi concluído com sucesso. Ainda não existe um estágio atribuído ao seu perfil. "
                        "Aguarde a colocação pelo Diretor de Curso."
                    ),
                },
                status=status.HTTP_404_NOT_FOUND,
            )
        reconcile_expected_days_for_assignment(daily_log.assignment)
        daily_log = (
            InternshipDailyLog.objects.select_related(
                "assignment",
                "assignment__internship",
                "assignment__internship__company",
                "assignment__internship__company__user",
            )
            .prefetch_related(
                "entries",
                "entries__evidence_files",
                Prefetch(
                    "assignment__expected_log_days",
                    queryset=_expected_days_with_exception_queryset(),
                ),
            )
            .get(pk=daily_log.pk)
        )
        return Response(DailyLogMeSerializer(daily_log, context={"request": request}).data)


class StudentDailySummaryReportMeView(APIView):
    permission_classes = [IsAuthenticated, IsStudentUser]

    def _get_daily_log(self, request):
        daily_log = (
            InternshipDailyLog.objects.select_related(
                "assignment",
                "assignment__internship",
                "assignment__internship__company",
                "assignment__internship__course",
                "assignment__enrollment__school_year",
                "assignment__enrollment__student_profile__user",
            )
            .filter(student=request.user)
            .order_by("-updated_at")
            .first()
        )
        if not daily_log:
            raise ValidationError({"daily_summary_report": "Não existe um diário de estágio disponível para este aluno."})
        return daily_log

    def get(self, request, *args, **kwargs):
        daily_log = self._get_daily_log(request)
        report = get_or_build_daily_summary_report(daily_log.assignment)
        return Response(StudentDailySummaryReportSerializer(report, context={"request": request}).data)


class StudentDailySummaryReportSubmitView(APIView):
    permission_classes = [IsAuthenticated, IsStudentUser]

    def post(self, request, *args, **kwargs):
        daily_log = (
            InternshipDailyLog.objects.select_related(
                "assignment",
                "assignment__enrollment__student_profile__user",
            )
            .filter(student=request.user)
            .order_by("-updated_at")
            .first()
        )
        if not daily_log:
            raise ValidationError({"daily_summary_report": "Não existe um diário de estágio disponível para este aluno."})

        report = get_or_create_daily_summary_report(daily_log.assignment)
        created, readiness = submit_daily_summary_report(report, actor=request.user)
        if not created:
            raise ValidationError({"status": readiness["reasons"]})
        report.refresh_from_db()
        domain_audit.log(
            "daily_summary_report_submitted",
            actor=request.user,
            entity=report,
            metadata={"assignment_id": str(report.assignment_id)},
        )
        return Response(StudentDailySummaryReportSerializer(report, context={"request": request}).data)


class StudentExpectedDayExceptionUpsertView(APIView):
    permission_classes = [IsAuthenticated, IsStudentUser]

    def post(self, request, pk, *args, **kwargs):
        expected_day = get_object_or_404(
            InternshipExpectedLogDay.objects.select_related(
                "assignment",
                "assignment__enrollment__student_profile__user",
                "assignment__daily_log",
            ),
            pk=pk,
        )
        serializer = StudentExpectedDayExceptionUpsertSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        exception = create_or_update_expected_day_exception(
            expected_day=expected_day,
            user=request.user,
            data=serializer.validated_data,
        )
        if exception.status == InternshipExpectedDayException.STATUS_PENDING:
            _cleanup_exception_rejected(exception)
        sync_assignment_notifications(expected_day.assignment)
        return Response(
            StudentExpectedDayExceptionSerializer(exception, context={"request": request}).data
        )


class StudentExpectedDayExceptionAttachmentUploadView(APIView):
    permission_classes = [IsAuthenticated, IsStudentUser]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, pk, *args, **kwargs):
        expected_day = get_object_or_404(
            InternshipExpectedLogDay.objects.select_related(
                "assignment",
                "assignment__enrollment__student_profile__user",
                "exception",
            ),
            pk=pk,
        )
        exception = add_exception_attachment(
            expected_day=expected_day,
            user=request.user,
            file=request.data.get("file"),
        )
        serializer = StudentExpectedDayExceptionAttachmentUploadSerializer(
            data=request.data,
            context={"request": request, "exception": exception},
        )
        serializer.is_valid(raise_exception=True)
        attachment = serializer.save()
        return Response(
            StudentExpectedDayExceptionAttachmentSerializer(
                attachment,
                context={"request": request},
            ).data,
            status=status.HTTP_201_CREATED,
        )


class DirectorExpectedDayExceptionViewSet(viewsets.GenericViewSet):
    queryset = InternshipExpectedDayException.objects.select_related(
        "expected_day",
        "expected_day__assignment",
        "expected_day__assignment__internship",
        "expected_day__assignment__internship__company",
        "expected_day__assignment__internship__course",
        "expected_day__assignment__enrollment",
        "expected_day__assignment__enrollment__student_profile__user",
    ).prefetch_related("attachments")
    permission_classes = [IsAuthenticated]
    serializer_class = DirectorExpectedDayExceptionListSerializer

    def get_queryset(self):
        _require_director_operational_context(self.request)
        assignment_qs = _director_daily_log_assignments_queryset(
            self.request,
            is_object_request=False,
        )
        qs = self.queryset.filter(expected_day__assignment__in=assignment_qs).annotate(
            has_attachments=Exists(
                InternshipExpectedDayExceptionAttachment.objects.filter(exception_id=OuterRef("pk"))
            )
        )

        status_param = (self.request.query_params.get("status") or "").strip().lower()
        if status_param in {choice[0] for choice in InternshipExpectedDayException.STATUS_CHOICES}:
            qs = qs.filter(status=status_param)

        assignment_param = (self.request.query_params.get("assignment") or "").strip()
        if assignment_param:
            qs = qs.filter(expected_day__assignment_id=assignment_param)

        student_param = (self.request.query_params.get("student") or "").strip()
        if student_param:
            qs = qs.filter(expected_day__assignment__enrollment__student_profile__user_id=student_param)

        date_from = (self.request.query_params.get("date_from") or "").strip()
        if date_from:
            qs = qs.filter(expected_day__expected_date__gte=date_from)

        date_to = (self.request.query_params.get("date_to") or "").strip()
        if date_to:
            qs = qs.filter(expected_day__expected_date__lte=date_to)

        return qs.order_by("status", "expected_day__expected_date", "-submitted_at")

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        serializer = self.get_serializer(page if page is not None else queryset, many=True, context={"request": request})
        if page is not None:
            return self.get_paginated_response(serializer.data)
        return Response(serializer.data)

    def retrieve(self, request, *args, **kwargs):
        exception = self.get_object()
        serializer = DirectorExpectedDayExceptionSerializer(exception, context={"request": request})
        return Response(serializer.data)


class DirectorExpectedDayExceptionReviewView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk, *args, **kwargs):
        _require_director_operational_context(request)
        exception = get_object_or_404(
            InternshipExpectedDayException.objects.select_related(
                "expected_day",
                "expected_day__assignment",
                "expected_day__assignment__internship",
                "expected_day__assignment__internship__course",
                "expected_day__assignment__enrollment",
                "expected_day__assignment__enrollment__school_year",
                "expected_day__assignment__enrollment__student_profile__user",
            ).filter(
                expected_day__assignment__in=_director_daily_log_assignments_queryset(
                    request,
                    is_object_request=True,
                )
            ),
            pk=pk,
        )
        serializer = DirectorExpectedDayExceptionReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        exception = review_expected_day_exception(
            exception=exception,
            user=request.user,
            decision=serializer.validated_data["decision"],
            note=serializer.validated_data.get("director_decision_note") or "",
        )
        sync_assignment_notifications(exception.expected_day.assignment)
        if exception.status == InternshipExpectedDayException.STATUS_REJECTED:
            _notify_exception_rejected(exception, actor=request.user)
        elif exception.status == InternshipExpectedDayException.STATUS_APPROVED:
            _notify_exception_approved(exception, actor=request.user)
        return Response(
            DirectorExpectedDayExceptionSerializer(exception, context={"request": request}).data
        )


class StudentDailyLogEntryViewSet(viewsets.ModelViewSet):
    queryset = InternshipDailyLogEntry.objects.select_related(
        "daily_log",
        "daily_log__student",
        "daily_log__assignment",
        "assignment",
        "assignment__internship",
    )
    serializer_class = DailyLogEntryWriteSerializer
    permission_classes = [IsAuthenticated, IsStudentUser]
    http_method_names = ["post", "patch", "head", "options"]

    def get_queryset(self):
        return self.queryset.filter(daily_log__student=self.request.user).annotate(evidence_count=Count("evidence_files", distinct=True))

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        entry = serializer.save()
        sync_assignment_notifications(entry.assignment)
        output = DailyLogEntryWriteSerializer(entry, context={"request": request})
        return Response(output.data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        entry = self.get_object()
        previous_status = entry.status
        serializer = self.get_serializer(entry, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        entry = serializer.save()
        if (
            previous_status in {
                InternshipDailyLogEntry.STATUS_NEEDS_CHANGES,
                InternshipDailyLogEntry.STATUS_REOPENED,
            }
            and entry.status == InternshipDailyLogEntry.STATUS_SUBMITTED
        ):
            _cleanup_daily_log_rejected(entry)
        sync_assignment_notifications(entry.assignment)
        output = DailyLogEntryWriteSerializer(entry, context={"request": request})
        return Response(output.data)


class DailyLogEntryEvidenceView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def _get_student_entry(self, request, pk):
        return get_object_or_404(
            InternshipDailyLogEntry.objects.select_related("daily_log", "assignment"),
            pk=pk,
            daily_log__student=request.user,
        )

    def _get_director_entry(self, request, pk):
        queryset = _director_daily_log_entries_queryset(request, is_object_request=True)
        return get_object_or_404(queryset, pk=pk)

    def get(self, request, pk=None, *args, **kwargs):
        user = request.user
        if getattr(user, "role", None) == "student":
            entry = self._get_student_entry(request, pk)
        else:
            entry = self._get_director_entry(request, pk)

        evidences = entry.evidence_files.select_related("uploaded_by").all()
        serializer = DailyLogEvidenceSerializer(evidences, many=True, context={"request": request})
        return Response(serializer.data)

    def post(self, request, pk=None, *args, **kwargs):
        if getattr(request.user, "role", None) != "student":
            raise PermissionDenied("Not allowed.")

        entry = self._get_student_entry(request, pk)
        serializer = DailyLogEvidenceUploadSerializer(
            data=request.data,
            context={"request": request, "entry": entry},
        )
        serializer.is_valid(raise_exception=True)
        evidence = serializer.save()
        output = DailyLogEvidenceSerializer(evidence, context={"request": request})
        return Response(output.data, status=status.HTTP_201_CREATED)


class DailyLogEvidenceDeleteView(APIView):
    permission_classes = [IsAuthenticated, IsStudentUser]

    def delete(self, request, pk=None, *args, **kwargs):
        evidence = get_object_or_404(
            InternshipDailyLogEvidence.objects.select_related("entry", "entry__daily_log"),
            pk=pk,
            entry__daily_log__student=request.user,
        )
        if evidence.entry.status not in set(InternshipDailyLogEntry.STUDENT_EDITABLE_STATUSES):
            raise ValidationError({"detail": "Este registo já não permite alterações."})

        evidence.file.delete(save=False)
        evidence.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class DirectorDailyLogEntryViewSet(viewsets.GenericViewSet):
    queryset = InternshipDailyLogEntry.objects.select_related(
        "daily_log",
        "daily_log__student",
        "daily_log__company",
        "daily_log__assignment",
        "assignment",
        "assignment__internship",
        "assignment__internship__company",
        "assignment__internship__course",
        "assignment__enrollment",
        "assignment__enrollment__school_year",
        "reviewed_by",
    ).prefetch_related(
        Prefetch(
            "assignment__expected_log_days",
            queryset=_expected_days_with_exception_queryset(),
        )
    )
    permission_classes = [IsAuthenticated]

    # Write actions (pedagogical validation, bulk validation and reopen) are the
    # exclusive authority of the Course Director and require the
    # ``can_manage_daily_logs`` capability. Read actions stay on plain
    # ``IsAuthenticated`` so the frontend can still render the contextual
    # "waiting" state with empty data (see ``_require_director_operational_context``).
    _WRITE_ACTIONS = {"review", "bulk_review", "reopen"}

    def get_permissions(self):
        if getattr(self, "action", None) in self._WRITE_ACTIONS:
            return [IsAuthenticated(), CanManageDailyLogs()]
        return [IsAuthenticated()]

    def _resolve_effective_school_year_code(self):
        return get_effective_school_year(self.request).code

    def _is_object_keyed_request(self):
        lookup_kwarg = self.lookup_url_kwarg or self.lookup_field or "pk"
        return bool(self.kwargs.get(lookup_kwarg))

    def _require_director_operational_context(self):
        return _require_director_operational_context(self.request)

    def get_queryset(self):
        self._require_director_operational_context()
        qs = _director_daily_log_entries_queryset(self.request, is_object_request=self._is_object_keyed_request())

        status_param = (self.request.query_params.get("status") or "").strip().lower()
        if status_param:
            valid_statuses = {choice[0] for choice in InternshipDailyLogEntry.STATUS_CHOICES}
            if status_param in valid_statuses:
                qs = qs.filter(status=status_param)

        student_param = (self.request.query_params.get("student") or self.request.query_params.get("student_id") or "").strip()
        if student_param:
            qs = qs.filter(daily_log__student_id=student_param)

        company = (self.request.query_params.get("company") or "").strip()
        if company:
            if company.isdigit():
                qs = qs.filter(daily_log__company_id=int(company))
            else:
                qs = qs.filter(
                    Q(daily_log__company__uuid__iexact=company)
                    | Q(daily_log__company__legal_name__icontains=company)
                    | Q(daily_log__company__trade_name__icontains=company)
                    | Q(daily_log__company__company_email__icontains=company)
                )

        course = (self.request.query_params.get("course") or "").strip()
        if course:
            if course.isdigit():
                qs = qs.filter(assignment__internship__course_id=int(course))
            else:
                qs = qs.filter(
                    Q(assignment__internship__course__code__icontains=course)
                    | Q(assignment__internship__course__name__icontains=course)
                )

        assignment_param = (self.request.query_params.get("assignment") or self.request.query_params.get("assignment_id") or "").strip()
        if assignment_param:
            qs = qs.filter(assignment_id=assignment_param)

        search = (self.request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(daily_log__student__email__icontains=search)
                | Q(daily_log__student__first_name__icontains=search)
                | Q(daily_log__student__last_name__icontains=search)
                | Q(daily_log__student__student_profile__details__full_name__icontains=search)
                | Q(assignment__internship__title__icontains=search)
                | Q(daily_log__company__legal_name__icontains=search)
                | Q(daily_log__company__trade_name__icontains=search)
                | Q(activities_summary__icontains=search)
            )

        return qs.order_by("-updated_at", "-entry_date")

    def _get_summary_assignments(self):
        qs = _director_daily_log_assignments_queryset(
            self.request,
            is_object_request=self._is_object_keyed_request(),
        )

        student_param = (self.request.query_params.get("student") or self.request.query_params.get("student_id") or "").strip()
        if student_param:
            qs = qs.filter(enrollment__student_profile__user_id=student_param)

        company = (self.request.query_params.get("company") or "").strip()
        if company:
            if company.isdigit():
                qs = qs.filter(internship__company_id=int(company))
            else:
                qs = qs.filter(
                    Q(internship__company__uuid__iexact=company)
                    | Q(internship__company__legal_name__icontains=company)
                    | Q(internship__company__trade_name__icontains=company)
                    | Q(internship__company__company_email__icontains=company)
                )

        course = (self.request.query_params.get("course") or "").strip()
        if course:
            if course.isdigit():
                qs = qs.filter(internship__course_id=int(course))
            else:
                qs = qs.filter(
                    Q(internship__course__code__icontains=course)
                    | Q(internship__course__name__icontains=course)
                )

        assignment_param = (self.request.query_params.get("assignment") or self.request.query_params.get("assignment_id") or "").strip()
        if assignment_param:
            qs = qs.filter(pk=assignment_param)

        search = (self.request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(enrollment__student_profile__user__email__icontains=search)
                | Q(enrollment__student_profile__user__first_name__icontains=search)
                | Q(enrollment__student_profile__user__last_name__icontains=search)
                | Q(enrollment__student_profile__details__full_name__icontains=search)
                | Q(internship__title__icontains=search)
                | Q(internship__company__legal_name__icontains=search)
                | Q(internship__company__trade_name__icontains=search)
            )

        return qs.distinct()

    @action(detail=False, methods=["get"], url_path="summary")
    def summary(self, request):
        queryset = self.get_queryset()
        missing_expected_days_count = 0
        students_with_missing_days_count = 0
        students_with_3plus_missing_days_count = 0
        assignments = self._get_summary_assignments()
        for assignment in assignments:
            reconcile_expected_days_for_assignment(assignment)
            missing_count = count_missing_expected_days(assignment)
            missing_expected_days_count += missing_count
            if missing_count > 0:
                students_with_missing_days_count += 1
            if missing_count >= 3:
                students_with_3plus_missing_days_count += 1
        return Response(
            {
                "submitted_count": queryset.filter(status=InternshipDailyLogEntry.STATUS_SUBMITTED).count(),
                "needs_changes_count": queryset.filter(status=InternshipDailyLogEntry.STATUS_NEEDS_CHANGES).count(),
                "approved_recent_count": queryset.filter(
                    status=InternshipDailyLogEntry.STATUS_APPROVED,
                    reviewed_at__gte=timezone.now() - timedelta(days=7),
                ).count(),
                "missing_expected_days_count": missing_expected_days_count,
                "students_with_missing_days_count": students_with_missing_days_count,
                "students_with_3plus_missing_days_count": students_with_3plus_missing_days_count,
            }
        )

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        serializer = DirectorDailyLogEntryListSerializer(page if page is not None else queryset, many=True, context={"request": request})
        if page is not None:
            return self.get_paginated_response(serializer.data)
        return Response(serializer.data)

    def retrieve(self, request, *args, **kwargs):
        entry = self.get_object()
        serializer = DirectorDailyLogEntryDetailSerializer(entry, context={"request": request})
        return Response(serializer.data)

    @action(detail=True, methods=["post"], url_path="review")
    def review(self, request, pk=None):
        entry = self.get_object()
        serializer = DirectorDailyLogReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ensure_assignment_not_closed(entry.assignment)

        if entry.status != InternshipDailyLogEntry.STATUS_SUBMITTED:
            raise ConflictError("Only submitted entries can be reviewed.")

        decision = serializer.validated_data["decision"]
        entry.status = (
            InternshipDailyLogEntry.STATUS_APPROVED
            if decision == "approved"
            else InternshipDailyLogEntry.STATUS_NEEDS_CHANGES
        )
        entry.reviewed_at = timezone.now()
        entry.reviewed_by = request.user
        entry.director_feedback = serializer.validated_data.get("director_feedback") or ""
        entry.save(update_fields=["status", "reviewed_at", "reviewed_by", "director_feedback", "updated_at"])
        sync_assignment_notifications(entry.assignment)
        if decision == "needs_changes":
            _notify_daily_log_rejected(entry, actor=request.user)
        elif decision == "approved":
            _notify_extraordinary_entry_approved(entry, actor=request.user)
        domain_audit.log(
            "daily_log_entry_reviewed",
            actor=request.user,
            entity=entry,
            metadata={"decision": decision},
        )
        entry = self.get_queryset().get(pk=entry.pk)
        return Response(DirectorDailyLogEntryDetailSerializer(entry, context={"request": request}).data)

    @action(detail=False, methods=["post"], url_path="bulk-review")
    def bulk_review(self, request):
        serializer = DirectorDailyLogBulkReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        entry_ids = serializer.validated_data["entry_ids"]
        decision = serializer.validated_data["decision"]
        director_feedback = serializer.validated_data.get("director_feedback") or ""
        scoped_ids = set(self.get_queryset().filter(pk__in=entry_ids).values_list("pk", flat=True))

        with transaction.atomic():
            if len(scoped_ids) != len(entry_ids):
                raise ValidationError({"entry_ids": "Um ou mais registos selecionados não estão disponíveis no seu âmbito."})
            entries = list(
                InternshipDailyLogEntry.objects.select_related("daily_log", "assignment")
                .select_for_update()
                .filter(pk__in=entry_ids)
            )

            invalid_entries = [entry.id for entry in entries if entry.status != InternshipDailyLogEntry.STATUS_SUBMITTED]
            if invalid_entries:
                raise ConflictError("Only submitted entries can be reviewed.")

            reviewed_ids = []
            for entry in entries:
                ensure_assignment_not_closed(entry.assignment)
                entry.status = (
                    InternshipDailyLogEntry.STATUS_APPROVED
                    if decision == "approved"
                    else InternshipDailyLogEntry.STATUS_NEEDS_CHANGES
                )
                entry.reviewed_at = timezone.now()
                entry.reviewed_by = request.user
                entry.director_feedback = director_feedback
                entry.save(update_fields=["status", "reviewed_at", "reviewed_by", "director_feedback", "updated_at"])
                if decision == "needs_changes":
                    _notify_daily_log_rejected(entry, actor=request.user)
                elif decision == "approved":
                    _notify_extraordinary_entry_approved(entry, actor=request.user)
                domain_audit.log(
                    "daily_log_entry_reviewed",
                    actor=request.user,
                    entity=entry,
                    metadata={"decision": decision, "bulk": True},
                )
                reviewed_ids.append(entry.id)
            reviewed_assignments = {entry.assignment_id: entry.assignment for entry in entries}

        for assignment in reviewed_assignments.values():
            sync_assignment_notifications(assignment)

        return Response(
            {
                "reviewed_count": len(reviewed_ids),
                "reviewed_ids": reviewed_ids,
                "decision": decision,
            }
        )

    @action(detail=True, methods=["post"], url_path="reopen")
    def reopen(self, request, pk=None):
        """Reabertura auditada de um registo já validado pelo DC.

        Apenas o Diretor de Curso pode reabrir um dia validado (estado
        ``approved``). A reabertura exige motivo obrigatório e devolve o registo
        a ``needs_changes``; o ``save()`` recalcula os expected days via
        ``reconcile_expected_days_for_assignment`` e o dia deixa de contar como
        cumprido. O histórico (autor, instante, estado anterior/novo, motivo e
        origem da divergência) fica registado em ``DomainEvent`` via
        ``domain_audit``.
        """
        entry = self.get_object()
        serializer = DirectorDailyLogReopenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ensure_assignment_not_closed(entry.assignment)

        if entry.status != InternshipDailyLogEntry.STATUS_APPROVED:
            raise ConflictError("Apenas registos validados podem ser reabertos.")

        previous_status = entry.status
        reason = serializer.validated_data["reason"]
        divergence_origin = serializer.validated_data.get("divergence_origin") or ""

        with transaction.atomic():
            entry.status = InternshipDailyLogEntry.STATUS_REOPENED
            entry.reviewed_at = timezone.now()
            entry.reviewed_by = request.user
            entry.director_feedback = reason
            entry.save(update_fields=["status", "reviewed_at", "reviewed_by", "director_feedback", "updated_at"])
            DailyLogEntryReopenHistory.objects.create(
                entry=entry,
                reopened_by=request.user,
                previous_status=previous_status,
                new_status=entry.status,
                reason=reason,
                divergence_origin=divergence_origin,
            )

        sync_assignment_notifications(entry.assignment)
        _notify_daily_log_reopened(entry, actor=request.user, reason=reason)
        domain_audit.log(
            "daily_log_entry_reopened",
            actor=request.user,
            entity=entry,
            metadata={
                "previous_status": previous_status,
                "new_status": entry.status,
                "reason": reason,
                "divergence_origin": divergence_origin,
            },
        )
        entry = self.get_queryset().get(pk=entry.pk)
        return Response(DirectorDailyLogEntryDetailSerializer(entry, context={"request": request}).data)

    @action(detail=True, methods=["post"], url_path="cancel")
    def cancel(self, request, pk=None):
        with transaction.atomic():
            assignment = get_object_or_404(InternshipAssignment.objects.select_for_update(), pk=pk)
            assignment = _transition_assignment_status(
                assignment=assignment,
                actor=request.user,
                target_status=InternshipAssignment.STATUS_CANCELLED,
            )
        _notify_assignment_status(assignment, actor=request.user, target_status=InternshipAssignment.STATUS_CANCELLED)
        return Response(AssignmentSerializer(assignment, context={"request": request}).data)


class DirectorDailySummaryReportViewSet(viewsets.GenericViewSet):
    queryset = InternshipDailySummaryReport.objects.select_related(
        "assignment",
        "assignment__internship",
        "assignment__internship__company",
        "assignment__internship__course",
        "assignment__enrollment",
        "assignment__enrollment__school_year",
        "assignment__enrollment__student_profile__user",
        "submitted_by",
        "reviewed_by",
    )
    permission_classes = [IsAuthenticated]

    def _require_context(self):
        return _require_director_operational_context(self.request)

    def _base_queryset(self, *, is_object_request=False):
        assignment_qs = _director_daily_log_assignments_queryset(self.request, is_object_request=is_object_request)
        return self.queryset.filter(assignment__in=assignment_qs).exclude(status=InternshipDailySummaryReport.STATUS_DRAFT)

    def get_queryset(self):
        self._require_context()
        is_object_request = bool(self.kwargs.get(self.lookup_url_kwarg or self.lookup_field or "pk"))
        qs = self._base_queryset(is_object_request=is_object_request)

        status_param = (self.request.query_params.get("status") or "").strip().lower()
        if status_param in {choice[0] for choice in InternshipDailySummaryReport.STATUS_CHOICES}:
            qs = qs.filter(status=status_param)

        student_param = (self.request.query_params.get("student") or self.request.query_params.get("student_id") or "").strip()
        if student_param:
            qs = qs.filter(assignment__enrollment__student_profile__user_id=student_param)

        company = (self.request.query_params.get("company") or "").strip()
        if company:
            if company.isdigit():
                qs = qs.filter(assignment__internship__company_id=int(company))
            else:
                qs = qs.filter(
                    Q(assignment__internship__company__uuid__iexact=company)
                    | Q(assignment__internship__company__legal_name__icontains=company)
                    | Q(assignment__internship__company__trade_name__icontains=company)
                )

        search = (self.request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(assignment__enrollment__student_profile__user__email__icontains=search)
                | Q(assignment__enrollment__student_profile__user__first_name__icontains=search)
                | Q(assignment__enrollment__student_profile__user__last_name__icontains=search)
                | Q(assignment__internship__title__icontains=search)
                | Q(assignment__internship__company__legal_name__icontains=search)
                | Q(assignment__internship__company__trade_name__icontains=search)
            )
        return qs.order_by("-submitted_at", "-updated_at")

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        serializer = DirectorDailySummaryReportListSerializer(page if page is not None else queryset, many=True, context={"request": request})
        if page is not None:
            return self.get_paginated_response(serializer.data)
        return Response(serializer.data)

    def retrieve(self, request, *args, **kwargs):
        report = self.get_object()
        serializer = DirectorDailySummaryReportListSerializer(report, context={"request": request})
        return Response(serializer.data)

    @action(detail=True, methods=["post"], url_path="review")
    def review(self, request, pk=None):
        report = self.get_object()
        serializer = DailySummaryReportReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            report = review_daily_summary_report(
                report,
                actor=request.user,
                decision=serializer.validated_data["decision"],
                feedback=serializer.validated_data.get("review_feedback") or "",
            )
        except ValueError as exc:
            raise ConflictError(str(exc))
        domain_audit.log(
            "daily_summary_report_reviewed",
            actor=request.user,
            entity=report,
            metadata={"decision": serializer.validated_data["decision"]},
        )
        report.refresh_from_db()
        return Response(DirectorDailySummaryReportListSerializer(report, context={"request": request}).data)


class CompanyInternshipViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = InternshipAssignment.objects.select_related(
        "internship",
        "internship__company",
        "internship__course",
        "enrollment",
        "enrollment__school_year",
        "enrollment__student_profile",
        "enrollment__student_profile__user",
        "enrollment__student_profile__details",
        "company_evaluated_by",
        "company_tutor",
        "company_location",
        "daily_summary_report",
        "final_evaluation",
    ).prefetch_related(
        Prefetch(
            "expected_log_days",
            queryset=_expected_days_with_exception_queryset(),
        )
    )
    permission_classes = [IsAuthenticated, IsCompanyUser, IsApprovedCompany]

    def get_queryset(self):
        user = self.request.user
        profile = getattr(user, "company_profile", None)
        if not profile:
            raise PermissionDenied("Company profile required.")

        qs = self.queryset.filter(internship__company=profile)
        qs = apply_school_year_scope(qs, "enrollment__school_year", self.request)
        is_object_request = bool(self.kwargs.get(self.lookup_url_kwarg or self.lookup_field or "pk"))
        if is_object_request:
            return qs.order_by("-proposed_at")

        course = (self.request.query_params.get("course") or "").strip()
        if course:
            if course.isdigit():
                qs = qs.filter(internship__course_id=int(course))
            else:
                qs = qs.filter(
                    Q(internship__course__code__icontains=course)
                    | Q(internship__course__name__icontains=course)
                )

        status_param = (self.request.query_params.get("status") or "").strip().lower()
        if status_param:
            assignment_statuses = {choice[0] for choice in InternshipAssignment.STATUS_CHOICES}
            internship_statuses = {choice[0] for choice in Internship.STATUS_CHOICES}
            if status_param in assignment_statuses:
                qs = qs.filter(status=status_param)
            elif status_param in internship_statuses:
                qs = qs.filter(internship__status=status_param)

        search = (self.request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(enrollment__student_profile__user__email__icontains=search)
                | Q(enrollment__student_profile__user__first_name__icontains=search)
                | Q(enrollment__student_profile__user__last_name__icontains=search)
                | Q(enrollment__student_profile__details__full_name__icontains=search)
                | Q(enrollment__student_profile__details__student_number__icontains=search)
                | Q(internship__title__icontains=search)
                | Q(internship__course__name__icontains=search)
                | Q(internship__course__code__icontains=search)
            )
        return qs.order_by("-proposed_at")

    def get_serializer_class(self):
        if self.action == "retrieve":
            return CompanyInternshipDetailSerializer
        if self.action == "daily_log_entries":
            return CompanyDailyLogEntryReadSerializer
        if self.action == "evaluate":
            return CompanyAssignmentEvaluationSerializer
        if self.action == "final_evaluation":
            return CompanyFinalEvaluationUpsertSerializer
        if self.action == "submit_final_evaluation":
            return CompanyFinalEvaluationSubmitSerializer
        if self.action == "request_interruption":
            return CompanyAssignmentInterruptionRequestSerializer
        return CompanyInternshipListSerializer

    @action(detail=True, methods=["get"], url_path="daily-log-entries")
    def daily_log_entries(self, request, pk=None):
        assignment = self.get_object()
        try:
            daily_log = assignment.daily_log
        except InternshipDailyLog.DoesNotExist:
            return self.get_paginated_response([])

        queryset = daily_log.entries.annotate(
            evidence_count=Count("evidence_files", distinct=True)
        )

        status_param = (request.query_params.get("status") or "").strip().lower()
        if status_param:
            allowed = {choice[0] for choice in InternshipDailyLogEntry.STATUS_CHOICES}
            if status_param in allowed:
                queryset = queryset.filter(status=status_param)

        search = (request.query_params.get("search") or "").strip()
        if search:
            queryset = queryset.filter(
                Q(activities_summary__icontains=search)
                | Q(observations_by_student__icontains=search)
            )

        queryset = queryset.order_by("-entry_date", "-updated_at")
        page = self.paginate_queryset(queryset)
        serializer = CompanyDailyLogEntryReadSerializer(page or queryset, many=True, context={"request": request})
        if page is not None:
            return self.get_paginated_response(serializer.data)
        return Response(serializer.data)

    @action(detail=True, methods=["post"], url_path=r"daily-log-entries/(?P<entry_id>[^/.]+)/review")
    def review_daily_log_entry(self, request, pk=None, entry_id=None):
        from internships.permissions import assignment_operated_by_institutional_company

        assignment = self.get_object()
        if not assignment_operated_by_institutional_company(assignment):
            raise PermissionDenied(
                "A empresa só pode validar sumários/presenças quando não há tutor operacional atribuído."
            )

        serializer = DirectorDailyLogReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if serializer.validated_data["decision"] == "approved":
            raise PermissionDenied(
                "A validação pedagógica do sumário é exclusiva do Diretor de Curso; a empresa apenas sinaliza divergência."
            )
        ensure_assignment_not_closed(assignment)

        entry = get_object_or_404(
            InternshipDailyLogEntry.objects.select_related(
                "daily_log",
                "daily_log__student",
                "assignment",
                "reviewed_by",
            ).annotate(evidence_count=Count("evidence_files", distinct=True)),
            pk=entry_id,
            assignment=assignment,
        )
        if entry.status != InternshipDailyLogEntry.STATUS_SUBMITTED:
            raise ConflictError("Only submitted entries can be reviewed.")

        decision = serializer.validated_data["decision"]
        entry.status = (
            InternshipDailyLogEntry.STATUS_APPROVED
            if decision == "approved"
            else InternshipDailyLogEntry.STATUS_NEEDS_CHANGES
        )
        entry.reviewed_at = timezone.now()
        entry.reviewed_by = request.user
        entry.director_feedback = serializer.validated_data.get("director_feedback") or ""
        entry.save(update_fields=["status", "reviewed_at", "reviewed_by", "director_feedback", "updated_at"])
        sync_assignment_notifications(entry.assignment)
        _notify_daily_log_rejected(entry, actor=request.user)
        _notify_daily_log_divergence_to_directors(entry, actor=request.user)
        domain_audit.log(
            "daily_log_entry_divergence_signaled",
            actor=request.user,
            entity=entry,
            metadata={
                "decision": decision,
                "actor_role": "company",
                "assignment_id": str(assignment.id),
                "validation_type": "operational_divergence_signal",
            },
        )
        entry.refresh_from_db()
        entry.evidence_count = entry.evidence_files.count()
        return Response(CompanyDailyLogEntryReadSerializer(entry, context={"request": request}).data)

    @action(detail=True, methods=["post"], url_path=r"daily-log-entries/(?P<entry_id>[^/.]+)/confirm-attendance")
    def confirm_attendance_daily_log_entry(self, request, pk=None, entry_id=None):
        from internships.permissions import assignment_operated_by_institutional_company

        assignment = self.get_object()
        if not assignment_operated_by_institutional_company(assignment):
            raise PermissionDenied(
                "A empresa só confirma presença quando não há tutor operacional atribuído."
            )

        serializer = DailyLogAttendanceConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ensure_assignment_not_closed(assignment)

        entry = get_object_or_404(
            InternshipDailyLogEntry.objects.select_related("daily_log", "assignment"),
            pk=entry_id,
            assignment=assignment,
        )
        _apply_daily_log_attendance(
            entry,
            actor=request.user,
            attendance=serializer.validated_data["attendance"],
            note=serializer.validated_data.get("note"),
            actor_role="company",
        )
        entry.refresh_from_db()
        entry.evidence_count = entry.evidence_files.count()
        return Response(CompanyDailyLogEntryReadSerializer(entry, context={"request": request}).data)

    @action(detail=True, methods=["post"], url_path="evaluate")
    def evaluate(self, request, pk=None):
        assignment = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        if assignment.status not in [InternshipAssignment.STATUS_ACCEPTED, InternshipAssignment.STATUS_COMPLETED]:
            raise ValidationError({"status": "A avaliação da empresa só está disponível para estágios aceites ou concluídos."})

        assignment.company_classification = serializer.validated_data["classification"]
        assignment.company_evaluation_comment = serializer.validated_data.get("comment") or ""
        assignment.company_completion_confirmed = bool(
            serializer.validated_data.get("completion_confirmation", False)
        )
        assignment.company_evaluated_at = timezone.now()
        assignment.company_evaluated_by = request.user
        assignment.save(
            update_fields=[
                "company_classification",
                "company_evaluation_comment",
                "company_completion_confirmed",
                "company_evaluated_at",
                "company_evaluated_by",
            ]
        )
        domain_audit.log(
            "company_assignment_evaluated",
            actor=request.user,
            entity=assignment,
            metadata={
                "classification": assignment.company_classification,
                "completion_confirmed": assignment.company_completion_confirmed,
            },
        )
        _notify_company_evaluation_submitted(assignment, actor=request.user)
        return Response(CompanyInternshipDetailSerializer(assignment, context={"request": request}).data)

    def _ensure_company_can_write_final_evaluation(self, assignment):
        """Phase 5 — when a tutor is operating, the company stays read-only.

        The institutional account keeps GET (read) access to its assignments'
        final evaluation, but write paths are reserved for the tutor.
        """
        from internships.permissions import assignment_has_operational_tutor

        if assignment_has_operational_tutor(assignment):
            raise PermissionDenied(
                "A avaliação final está delegada ao tutor da empresa. "
                "A empresa institucional fica em modo de consulta."
            )

    @action(detail=True, methods=["get", "post"], url_path="final-evaluation")
    def final_evaluation(self, request, pk=None):
        assignment = self.get_object()
        if request.method == "GET":
            evaluation = get_object_or_404(
                InternshipFinalEvaluation.objects.select_related("assignment", "reviewed_by"),
                assignment=assignment,
            )
            return Response(CompanyFinalEvaluationSerializer(evaluation, context={"request": request}).data)

        self._ensure_company_can_write_final_evaluation(assignment)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            evaluation = upsert_company_final_evaluation(
                assignment=assignment,
                data=serializer.validated_data,
            )
        except ValueError as exc:
            raise ConflictError(str(exc))
        domain_audit.log(
            "assignment_final_evaluation_upserted",
            actor=request.user,
            entity=evaluation,
            metadata={
                "actor_role": "company",
                "delegated_to_tutor": False,
                "assignment_id": str(assignment.id),
            },
        )

        return Response(CompanyFinalEvaluationSerializer(evaluation, context={"request": request}).data)

    @action(detail=True, methods=["post"], url_path="final-evaluation/submit")
    def submit_final_evaluation(self, request, pk=None):
        assignment = self.get_object()
        self._ensure_company_can_write_final_evaluation(assignment)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            evaluation = submit_company_final_evaluation(assignment=assignment)
        except ValueError as exc:
            raise ConflictError(str(exc))

        _cleanup_final_evaluation_pending(assignment)
        domain_audit.log(
            "assignment_final_evaluation_submitted",
            actor=request.user,
            entity=evaluation,
            metadata={
                "actor_role": "company",
                "delegated_to_tutor": False,
                "assignment_id": str(assignment.id),
            },
        )
        return Response(CompanyFinalEvaluationSerializer(evaluation, context={"request": request}).data)

    @action(detail=True, methods=["post"], url_path="request-interruption")
    def request_interruption(self, request, pk=None):
        assignment = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            locked = get_object_or_404(InternshipAssignment.objects.select_for_update(), pk=assignment.pk)
            assignment = _request_assignment_interruption(
                assignment=locked,
                actor=request.user,
                reason=serializer.validated_data["reason"],
            )

        _notify_assignment_interruption_requested(assignment, actor=request.user)
        return Response(CompanyInternshipDetailSerializer(assignment, context={"request": request}).data)

    # ------------------------------------------------------------------
    # Phase 3 — assign/remove tutor + location
    # ------------------------------------------------------------------

    def _require_institutional_company(self):
        # Defense-in-depth. ``IsCompanyUser`` on the viewset already enforces
        # ``role == "company"``, but explicit checks in these bodies keep
        # tutor accounts out even if a future change widens the outer
        # permission to ``is_company_side``.
        user = self.request.user
        if not policy_is_company(user):
            raise PermissionDenied("Apenas a conta institucional pode atribuir tutor/unidade.")
        return user

    def _resolve_company_tutor(self, *, value):
        from users.models import CompanyTutor

        try:
            tutor_id = int(value)
        except (TypeError, ValueError):
            raise ValidationError({"company_tutor": "Identificador de tutor inválido."})
        try:
            tutor = (
                CompanyTutor.objects.select_related("user", "company")
                .get(pk=tutor_id)
            )
        except CompanyTutor.DoesNotExist:
            raise ValidationError({"company_tutor": "Tutor não encontrado."})
        return tutor

    def _resolve_company_location(self, *, company, value):
        from users.models import CompanyLocation

        try:
            location_id = int(value)
        except (TypeError, ValueError):
            raise ValidationError({"company_location": "Identificador de unidade inválido."})
        try:
            location = CompanyLocation.objects.get(pk=location_id)
        except CompanyLocation.DoesNotExist:
            raise ValidationError({"company_location": "Unidade não encontrada."})
        if location.company_id != company.id:
            raise ValidationError({"company_location": "A unidade não pertence à empresa."})
        if not location.is_active:
            raise ValidationError({"company_location": "A unidade está inativa."})
        return location

    @action(detail=True, methods=["post"], url_path="assign-tutor")
    def assign_tutor(self, request, pk=None):
        self._require_institutional_company()
        assignment = self.get_object()
        company = assignment.internship.company
        if not company.uses_tutors:
            raise ValidationError(
                {
                    "detail": (
                        "A empresa não tem o modo de tutores ativo. Ative-o em "
                        "definições antes de atribuir tutores."
                    )
                }
            )
        value = (request.data or {}).get("company_tutor")
        if value in (None, ""):
            raise ValidationError({"company_tutor": "Tutor obrigatório."})
        tutor = self._resolve_company_tutor(value=value)
        reason = (request.data or {}).get("reason") or ""
        note = (request.data or {}).get("note") or ""

        assignment = assign_assignment_tutor(
            assignment,
            tutor=tutor,
            actor=request.user,
            reason=reason,
            note=note,
        )
        return Response(CompanyInternshipDetailSerializer(assignment, context={"request": request}).data)

    @action(detail=True, methods=["post"], url_path="remove-tutor")
    def remove_tutor(self, request, pk=None):
        self._require_institutional_company()
        assignment = self.get_object()
        previous_tutor = assignment.company_tutor
        if previous_tutor is None:
            return Response(
                CompanyInternshipDetailSerializer(assignment, context={"request": request}).data
            )
        reason = ((request.data or {}).get("reason") or "").strip()
        if not reason:
            raise ValidationError({"reason": "Motivo obrigatório para remover o tutor."})
        note = (request.data or {}).get("note") or ""
        assignment = remove_assignment_tutor(
            assignment,
            actor=request.user,
            reason=reason,
            note=note,
        )
        return Response(CompanyInternshipDetailSerializer(assignment, context={"request": request}).data)

    @action(detail=True, methods=["post"], url_path="assign-location")
    def assign_location(self, request, pk=None):
        self._require_institutional_company()
        assignment = self.get_object()
        company = assignment.internship.company
        value = (request.data or {}).get("company_location")
        if value in (None, ""):
            raise ValidationError({"company_location": "Unidade obrigatória."})
        location = self._resolve_company_location(company=company, value=value)
        with transaction.atomic():
            locked = InternshipAssignment.objects.select_for_update().get(pk=assignment.pk)
            locked.company_location = location
            locked.save(update_fields=["company_location"])
        assignment.refresh_from_db()
        return Response(CompanyInternshipDetailSerializer(assignment, context={"request": request}).data)

    @action(detail=True, methods=["post"], url_path="remove-location")
    def remove_location(self, request, pk=None):
        self._require_institutional_company()
        assignment = self.get_object()
        if assignment.company_location_id is None:
            return Response(
                CompanyInternshipDetailSerializer(assignment, context={"request": request}).data
            )
        with transaction.atomic():
            locked = InternshipAssignment.objects.select_for_update().get(pk=assignment.pk)
            locked.company_location = None
            locked.save(update_fields=["company_location"])
        assignment.refresh_from_db()
        return Response(CompanyInternshipDetailSerializer(assignment, context={"request": request}).data)


class TutorAssignmentViewSet(viewsets.ReadOnlyModelViewSet):
    """Phase 3 — read-only namespace for company-tutor accounts.

    The tutor sees only assignments where they are the attached
    ``company_tutor``. No mutations are exposed on this viewset; operational
    actions (validate daily logs, approve exceptions, submit evaluations)
    remain with the institutional company account in Phase 3 and only
    migrate to the tutor in Phase 4+.

    Serializers reuse the company-side payloads so the tutor sees the same
    shape on list and detail. Object-level access is gated by
    ``IsAssignmentTutor`` as defense-in-depth on top of the queryset
    filter — even a crafted URL with someone else's id resolves to 404.
    """

    queryset = InternshipAssignment.objects.select_related(
        "internship",
        "internship__company",
        "internship__course",
        "enrollment",
        "enrollment__school_year",
        "enrollment__student_profile",
        "enrollment__student_profile__user",
        "enrollment__student_profile__details",
        "company_tutor",
        "company_location",
        "company_evaluated_by",
        "daily_summary_report",
        "final_evaluation",
    ).prefetch_related(
        Prefetch(
            "expected_log_days",
            queryset=_expected_days_with_exception_queryset(),
        )
    )

    def get_permissions(self):
        from ..permissions import IsAssignmentTutor, IsCompanyTutorUser

        return [IsAuthenticated(), IsCompanyTutorUser(), IsAssignmentTutor()]

    def get_queryset(self):
        user = self.request.user
        if not user or not user.is_authenticated:
            return InternshipAssignment.objects.none()
        qs = self.queryset.filter(company_tutor=user)
        qs = apply_school_year_scope(qs, "enrollment__school_year", self.request)
        status_param = (self.request.query_params.get("status") or "").strip().lower()
        if status_param:
            allowed = {choice[0] for choice in InternshipAssignment.STATUS_CHOICES}
            if status_param in allowed:
                qs = qs.filter(status=status_param)
        return qs.order_by("-proposed_at")

    def get_serializer_class(self):
        if self.action == "retrieve":
            return CompanyInternshipDetailSerializer
        if self.action in {"final_evaluation", "submit_final_evaluation"}:
            return CompanyFinalEvaluationUpsertSerializer
        return CompanyInternshipListSerializer

    def _history_exception_payload(self, exception):
        if exception is None:
            return None
        has_attachments = bool(getattr(exception, "has_attachments", False))
        if not has_attachments:
            prefetched = getattr(exception, "_prefetched_objects_cache", {}).get("attachments")
            has_attachments = len(prefetched) > 0 if prefetched is not None else exception.attachments.exists()
        return {
            "id": str(exception.id),
            "exception_type": exception.exception_type,
            "reason_code": exception.reason_code,
            "status": exception.status,
            "student_note": exception.student_note,
            "director_decision_note": exception.director_decision_note,
            "requires_compensation": exception.requires_compensation,
            "compensation_date": exception.compensation_date,
            "compensation_expected_day": exception.compensation_expected_day_id,
            "submitted_at": exception.submitted_at,
            "reviewed_at": exception.reviewed_at,
            "has_attachments": has_attachments,
        }

    def _history_entry_payload(self, entry):
        if entry is None:
            return None
        evidence = getattr(entry, "evidence_count", None)
        if evidence is None:
            prefetched = getattr(entry, "_prefetched_objects_cache", {}).get("evidence_files")
            evidence = len(prefetched) if prefetched is not None else entry.evidence_files.count()
        return {
            "id": entry.id,
            "entry_date": entry.entry_date,
            "hours": entry.hours,
            "source_type": entry.source_type,
            "extraordinary_reason": entry.extraordinary_reason,
            "status": entry.status,
            "activities_summary": entry.activities_summary,
            "observations_by_student": entry.observations_by_student,
            "director_feedback": entry.director_feedback,
            "submitted_at": entry.submitted_at,
            "reviewed_at": entry.reviewed_at,
            "evidence_count": evidence,
        }

    def _history_status_for(self, expected_day=None, entry=None, exception=None):
        if exception is not None and exception.status == InternshipExpectedDayException.STATUS_APPROVED:
            if exception.exception_type == InternshipExpectedDayException.TYPE_ABSENCE:
                return "excused"
            if exception.exception_type == InternshipExpectedDayException.TYPE_NON_REQUIRED:
                return "not_required"
        if entry is not None:
            return entry.status
        if expected_day is not None:
            return expected_day.status
        return "pending"

    def _history_item_for_expected_day(self, expected_day):
        entry = getattr(expected_day, "entry", None)
        exception = getattr(expected_day, "exception", None)
        source_type = expected_day.source_type
        compensation_source = getattr(expected_day, "compensation_source_exception", None)
        compensation_for_date = None
        if compensation_source is not None:
            compensation_for_date = compensation_source.expected_day.expected_date
        return {
            "key": f"expected-{expected_day.id}",
            "date": expected_day.expected_date,
            "type": source_type,
            "status": self._history_status_for(expected_day=expected_day, entry=entry, exception=exception),
            "expected_day_id": expected_day.id,
            "expected_hours": expected_day.expected_hours,
            "hours": entry.hours if entry is not None else expected_day.expected_hours,
            "summary": entry.activities_summary if entry is not None else "",
            "observation": (
                entry.director_feedback
                if entry is not None and entry.director_feedback
                else (exception.director_decision_note if exception is not None else "")
            ),
            "entry": self._history_entry_payload(entry),
            "exception": self._history_exception_payload(exception),
            "compensation_for_date": compensation_for_date,
        }

    def _history_item_for_extra_entry(self, entry):
        return {
            "key": f"entry-{entry.id}",
            "date": entry.entry_date,
            "type": entry.source_type,
            "status": self._history_status_for(entry=entry),
            "expected_day_id": None,
            "expected_hours": None,
            "hours": entry.hours,
            "summary": entry.activities_summary,
            "observation": entry.director_feedback or entry.observations_by_student or entry.extraordinary_reason,
            "entry": self._history_entry_payload(entry),
            "exception": None,
            "compensation_for_date": None,
        }

    @action(detail=True, methods=["get"], url_path="history")
    def history(self, request, pk=None):
        assignment = self.get_object()
        reconcile_expected_days_for_assignment(assignment)
        expected_days = (
            InternshipExpectedLogDay.objects.filter(assignment=assignment)
            .select_related(
                "entry",
                "exception",
                "exception__compensation_expected_day",
                "compensation_source_exception",
                "compensation_source_exception__expected_day",
            )
            .prefetch_related("entry__evidence_files", "exception__attachments")
            .annotate(
                has_exception_attachments=Exists(
                    InternshipExpectedDayExceptionAttachment.objects.filter(
                        exception_id=OuterRef("exception__pk")
                    )
                )
            )
            .order_by("expected_date", "id")
        )
        entries_without_expected_day = (
            InternshipDailyLogEntry.objects.filter(assignment=assignment, expected_day__isnull=True)
            .select_related("daily_log", "assignment", "reviewed_by")
            .prefetch_related("evidence_files")
            .annotate(evidence_count=Count("evidence_files", distinct=True))
            .order_by("entry_date", "id")
        )
        items = [self._history_item_for_expected_day(day) for day in expected_days]
        items.extend(self._history_item_for_extra_entry(entry) for entry in entries_without_expected_day)
        items.sort(key=lambda item: (item["date"], item["key"]))
        return Response(
            {
                "assignment": str(assignment.id),
                "results": items,
            }
        )

    # ------------------------------------------------------------------
    # Phase 5 — tutor submits the final evaluation
    # ------------------------------------------------------------------

    def _ensure_tutor_operational(self, assignment):
        from internships.permissions import assignment_has_operational_tutor

        if not assignment_has_operational_tutor(assignment):
            raise PermissionDenied(
                "A operação por tutor não está ativa para este estágio."
            )

    @action(detail=True, methods=["get", "post"], url_path="final-evaluation")
    def final_evaluation(self, request, pk=None):
        assignment = self.get_object()
        if request.method == "GET":
            evaluation = get_object_or_404(
                InternshipFinalEvaluation.objects.select_related("assignment", "reviewed_by"),
                assignment=assignment,
            )
            return Response(
                CompanyFinalEvaluationSerializer(evaluation, context={"request": request}).data
            )

        self._ensure_tutor_operational(assignment)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            evaluation = upsert_company_final_evaluation(
                assignment=assignment,
                data=serializer.validated_data,
            )
        except ValueError as exc:
            raise ConflictError(str(exc))
        domain_audit.log(
            "assignment_final_evaluation_upserted",
            actor=request.user,
            entity=evaluation,
            metadata={
                "actor_role": "company_tutor",
                "delegated_to_tutor": True,
                "assignment_id": str(assignment.id),
            },
        )
        return Response(
            CompanyFinalEvaluationSerializer(evaluation, context={"request": request}).data
        )

    @action(detail=True, methods=["post"], url_path="final-evaluation/submit")
    def submit_final_evaluation(self, request, pk=None):
        assignment = self.get_object()
        self._ensure_tutor_operational(assignment)
        try:
            evaluation = submit_company_final_evaluation(assignment=assignment)
        except ValueError as exc:
            raise ConflictError(str(exc))
        _cleanup_final_evaluation_pending(assignment)
        # Record who actually submitted (the tutor) for downstream auditing.
        if evaluation.assignment.company_evaluated_by_id != request.user.id:
            evaluation.assignment.company_evaluated_by = request.user
            evaluation.assignment.company_evaluated_at = timezone.now()
            evaluation.assignment.save(
                update_fields=["company_evaluated_by", "company_evaluated_at"]
            )
        _notify_final_evaluation_submitted_by_tutor(assignment, actor=request.user)
        domain_audit.log(
            "assignment_final_evaluation_submitted",
            actor=request.user,
            entity=evaluation,
            metadata={
                "actor_role": "company_tutor",
                "delegated_to_tutor": True,
                "assignment_id": str(assignment.id),
            },
        )
        return Response(
            CompanyFinalEvaluationSerializer(evaluation, context={"request": request}).data
        )


# ---------------------------------------------------------------------------
# Phase 4 — operational tutor surface (daily-log review + exception review)
# ---------------------------------------------------------------------------


class _TutorOperationalGenericViewSet(viewsets.GenericViewSet):
    """Shared base for the tutor-operational viewsets.

    Establishes the contract that the caller must be a ``company_tutor``
    and that every object returned belongs to an assignment they own. The
    queryset of subclasses must restrict to ``assignment__company_tutor=user``
    (or the equivalent for exceptions) so a 404 is the worst outcome of
    a crafted id.
    """

    def get_permissions(self):
        from ..permissions import IsCompanyTutorUser, IsReviewTargetAssignmentTutor

        return [IsAuthenticated(), IsCompanyTutorUser(), IsReviewTargetAssignmentTutor()]


class TutorDailyLogEntryViewSet(_TutorOperationalGenericViewSet):
    """Phase 4 — tutor reviews daily-log entries on assignments they own.

    Mirrors the director's review action (status transitions, audit log,
    central notification sync) but is scoped to the tutor's assignments.
    The institutional company account is intentionally NOT given an
    operational review path here: it never had one before, and Phase 4
    keeps the contract that companies remain read-only on daily logs.
    """

    queryset = InternshipDailyLogEntry.objects.select_related(
        "daily_log",
        "daily_log__student",
        "daily_log__assignment",
        "assignment",
        "assignment__internship",
        "assignment__internship__company",
        "assignment__internship__course",
        "assignment__company_tutor",
        "reviewed_by",
    )

    def get_queryset(self):
        user = self.request.user
        if not user or not user.is_authenticated:
            return InternshipDailyLogEntry.objects.none()
        qs = self.queryset.filter(assignment__company_tutor=user)
        qs = apply_school_year_scope(qs, "assignment__enrollment__school_year", self.request)

        status_param = (self.request.query_params.get("status") or "").strip().lower()
        if status_param:
            valid = {choice[0] for choice in InternshipDailyLogEntry.STATUS_CHOICES}
            if status_param in valid:
                qs = qs.filter(status=status_param)

        assignment_param = (
            self.request.query_params.get("assignment")
            or self.request.query_params.get("assignment_id")
            or ""
        ).strip()
        if assignment_param:
            qs = qs.filter(assignment_id=assignment_param)

        return qs.order_by("-updated_at", "-entry_date")

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        serializer = DirectorDailyLogEntryListSerializer(
            page if page is not None else queryset, many=True, context={"request": request}
        )
        if page is not None:
            return self.get_paginated_response(serializer.data)
        return Response(serializer.data)

    def retrieve(self, request, *args, **kwargs):
        entry = self.get_object()
        return Response(
            DirectorDailyLogEntryDetailSerializer(entry, context={"request": request}).data
        )

    @action(detail=True, methods=["post"], url_path="review")
    def review(self, request, pk=None):
        from ..permissions import assignment_has_operational_tutor

        entry = self.get_object()
        if not assignment_has_operational_tutor(entry.assignment):
            raise PermissionDenied(
                "Esta atribuição não está configurada para operação por tutor."
            )
        serializer = DirectorDailyLogReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if serializer.validated_data["decision"] == "approved":
            raise PermissionDenied(
                "A validação pedagógica do sumário é exclusiva do Diretor de Curso; o tutor apenas sinaliza divergência."
            )
        ensure_assignment_not_closed(entry.assignment)

        if entry.status != InternshipDailyLogEntry.STATUS_SUBMITTED:
            raise ConflictError("Only submitted entries can be reviewed.")

        decision = serializer.validated_data["decision"]
        entry.status = InternshipDailyLogEntry.STATUS_NEEDS_CHANGES
        entry.reviewed_at = timezone.now()
        entry.reviewed_by = request.user
        entry.director_feedback = serializer.validated_data.get("director_feedback") or ""
        entry.save(
            update_fields=[
                "status",
                "reviewed_at",
                "reviewed_by",
                "director_feedback",
                "updated_at",
            ]
        )
        sync_assignment_notifications(entry.assignment)
        _notify_daily_log_rejected(entry, actor=request.user)
        _notify_daily_log_divergence_to_directors(entry, actor=request.user)
        domain_audit.log(
            "daily_log_entry_divergence_signaled",
            actor=request.user,
            entity=entry,
            metadata={
                "decision": decision,
                "actor_role": "company_tutor",
                "assignment_id": str(entry.assignment_id),
                "validation_type": "operational_divergence_signal",
            },
        )
        entry = self.get_queryset().get(pk=entry.pk)
        return Response(
            DirectorDailyLogEntryDetailSerializer(entry, context={"request": request}).data
        )

    @action(detail=True, methods=["post"], url_path="confirm-attendance")
    def confirm_attendance(self, request, pk=None):
        from ..permissions import assignment_has_operational_tutor

        entry = self.get_object()
        if not assignment_has_operational_tutor(entry.assignment):
            raise PermissionDenied(
                "Esta atribuição não está configurada para operação por tutor."
            )
        serializer = DailyLogAttendanceConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ensure_assignment_not_closed(entry.assignment)

        _apply_daily_log_attendance(
            entry,
            actor=request.user,
            attendance=serializer.validated_data["attendance"],
            note=serializer.validated_data.get("note"),
            actor_role="company_tutor",
        )
        entry = self.get_queryset().get(pk=entry.pk)
        return Response(
            DirectorDailyLogEntryDetailSerializer(entry, context={"request": request}).data
        )


class TutorExpectedDayExceptionViewSet(_TutorOperationalGenericViewSet):
    """Phase 4 — tutor reviews expected-day exceptions on owned assignments."""

    queryset = InternshipExpectedDayException.objects.select_related(
        "expected_day",
        "expected_day__assignment",
        "expected_day__assignment__internship",
        "expected_day__assignment__internship__company",
        "expected_day__assignment__internship__course",
        "expected_day__assignment__enrollment",
        "expected_day__assignment__enrollment__student_profile__user",
        "expected_day__assignment__company_tutor",
        "reviewed_by",
    ).prefetch_related("attachments")
    serializer_class = DirectorExpectedDayExceptionListSerializer

    def get_queryset(self):
        user = self.request.user
        if not user or not user.is_authenticated:
            return InternshipExpectedDayException.objects.none()
        qs = self.queryset.filter(expected_day__assignment__company_tutor=user).annotate(
            has_attachments=Exists(
                InternshipExpectedDayExceptionAttachment.objects.filter(exception_id=OuterRef("pk"))
            )
        )
        status_param = (self.request.query_params.get("status") or "").strip().lower()
        if status_param in {choice[0] for choice in InternshipExpectedDayException.STATUS_CHOICES}:
            qs = qs.filter(status=status_param)
        assignment_param = (self.request.query_params.get("assignment") or "").strip()
        if assignment_param:
            qs = qs.filter(expected_day__assignment_id=assignment_param)
        return qs.order_by("status", "expected_day__expected_date", "-submitted_at")

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        serializer = self.get_serializer(
            page if page is not None else queryset, many=True, context={"request": request}
        )
        if page is not None:
            return self.get_paginated_response(serializer.data)
        return Response(serializer.data)

    def retrieve(self, request, *args, **kwargs):
        exception = self.get_object()
        return Response(
            DirectorExpectedDayExceptionSerializer(exception, context={"request": request}).data
        )


class TutorExpectedDayExceptionReviewView(APIView):
    def get_permissions(self):
        from ..permissions import IsCompanyTutorUser, IsReviewTargetAssignmentTutor

        return [IsAuthenticated(), IsCompanyTutorUser(), IsReviewTargetAssignmentTutor()]

    def post(self, request, pk, *args, **kwargs):
        from ..permissions import assignment_has_operational_tutor

        user = request.user
        exception = get_object_or_404(
            InternshipExpectedDayException.objects.select_related(
                "expected_day",
                "expected_day__assignment",
                "expected_day__assignment__internship",
                "expected_day__assignment__internship__company",
                "expected_day__assignment__internship__course",
                "expected_day__assignment__enrollment",
                "expected_day__assignment__enrollment__school_year",
                "expected_day__assignment__enrollment__student_profile__user",
                "expected_day__assignment__company_tutor",
            ).filter(expected_day__assignment__company_tutor=user),
            pk=pk,
        )
        if not assignment_has_operational_tutor(exception.expected_day.assignment):
            raise PermissionDenied(
                "Esta atribuição não está configurada para operação por tutor."
            )
        # Object-level guard runs explicitly (APIView does not call it).
        self.check_object_permissions(request, exception)
        serializer = DirectorExpectedDayExceptionReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        exception = review_expected_day_exception(
            exception=exception,
            user=request.user,
            decision=serializer.validated_data["decision"],
            note=serializer.validated_data.get("director_decision_note") or "",
        )
        sync_assignment_notifications(exception.expected_day.assignment)
        if exception.status == InternshipExpectedDayException.STATUS_REJECTED:
            _notify_exception_rejected(exception, actor=request.user)
        elif exception.status == InternshipExpectedDayException.STATUS_APPROVED:
            _notify_exception_approved(exception, actor=request.user)
        domain_audit.log(
            "expected_day_exception_reviewed",
            actor=request.user,
            entity=exception,
            metadata={
                "decision": exception.status,
                "actor_role": "company_tutor",
                "assignment_id": str(exception.expected_day.assignment_id),
            },
        )
        return Response(
            DirectorExpectedDayExceptionSerializer(exception, context={"request": request}).data
        )


class TimesheetEntryViewSet(CourseScopedQuerysetMixin, viewsets.ModelViewSet):
    """Legacy timesheet surface.

    Mainline internship tracking now lives in the daily-log domain. This viewset
    remains only for historical compatibility, legacy reporting, and controlled
    override flows.
    """

    queryset = TimesheetEntry.objects.select_related("internship", "student", "approved_by")
    serializer_class = TimesheetEntrySerializer
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]

    _THROTTLE_SCOPES = {
        "create": "timesheet_write",
        "update": "timesheet_write",
        "partial_update": "timesheet_write",
        "submit": "timesheet_write",
        "approve": "timesheet_review",
        "reject": "timesheet_review",
    }

    def get_throttles(self):
        if getattr(settings, "DISABLE_THROTTLING", False):
            return []
        scope = self._THROTTLE_SCOPES.get(getattr(self, "action", None))
        if not scope:
            return []
        self.throttle_scope = scope
        return super().get_throttles()

    def _is_object_keyed_request(self):
        lookup_kwarg = self.lookup_url_kwarg or self.lookup_field or "pk"
        return bool(self.kwargs.get(lookup_kwarg))

    def _resolve_effective_school_year_code(self):
        year = get_effective_school_year(self.request)
        return year.code

    def _apply_student_course_scope(self, qs, course_ids, school_year_code=None):
        normalized_year = normalize_school_year_code(school_year_code) if school_year_code else None
        in_scope_enrollment = StudentEnrollment.objects.filter(
            student_profile__user_id=OuterRef("student_id"),
            course_id__in=course_ids,
        )
        any_enrollment_for_year = StudentEnrollment.objects.filter(
            student_profile__user_id=OuterRef("student_id"),
        )
        in_scope_profile = StudentProfile.objects.filter(
            user_id=OuterRef("student_id"),
            course_id__in=course_ids,
        )
        if normalized_year:
            in_scope_enrollment = in_scope_enrollment.filter(school_year__code=normalized_year)
            any_enrollment_for_year = any_enrollment_for_year.filter(school_year__code=normalized_year)

        scoped_qs = qs.annotate(
            _in_scope_enrollment=Exists(in_scope_enrollment),
            _has_year_enrollment=Exists(any_enrollment_for_year),
            _in_scope_profile=Exists(in_scope_profile),
        ).filter(
            Q(_in_scope_enrollment=True)
            | Q(_has_year_enrollment=False, _in_scope_profile=True)
        )
        if normalized_year:
            logger.warning(
                "timesheet_scope_profile_fallback_possible",
                extra={"school_year": normalized_year},
            )
            scoped_qs = scoped_qs.filter(
                Q(_in_scope_enrollment=True)
                | Q(
                    _has_year_enrollment=False,
                    _in_scope_profile=True,
                    student__student_profile__school_year=normalized_year,
                )
            )
        return scoped_qs

    def _apply_student_scope_entries(self, qs, scope_entries, school_year_code=None):
        normalized_year = normalize_school_year_code(school_year_code) if school_year_code else None
        assignment_scope = InternshipAssignment.objects.filter(
            internship_id=OuterRef("internship_id"),
            enrollment__student_profile__user_id=OuterRef("student_id"),
        )
        if normalized_year:
            assignment_scope = assignment_scope.filter(enrollment__school_year__code=normalized_year)
        assignment_scope = filter_queryset_by_course_scope_entries(
            assignment_scope,
            scope_entries,
            course_field="enrollment__course_id",
            curricular_year_field="enrollment__curricular_year",
            class_group_ref_field="enrollment__class_group_ref_id",
            class_group_field="enrollment__class_group",
        )
        return qs.filter(Exists(assignment_scope))

    def get_queryset(self):
        user = self.request.user
        acting_context = get_request_acting_context(self.request, user)
        effective_year = self._resolve_effective_school_year_code()
        if not user or not user.is_authenticated:
            return TimesheetEntry.objects.none()
        if user.is_staff:
            qs = self.queryset
        elif acting_context in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}:
            scope_entries = get_course_scope_entries_for_context(
                user,
                acting_context,
                school_year=effective_year,
            )
            if scope_entries is not None and not scope_entries:
                return self.queryset.none()
            qs = self._apply_student_scope_entries(self.queryset, scope_entries, effective_year)
        elif user.role == "staff_technician":
            course_ids = get_technician_course_ids(user, school_year=effective_year)
            if not course_ids:
                return self.queryset.none()
            qs = self._apply_student_course_scope(self.queryset, course_ids, effective_year)
        elif user.role == "student":
            qs = self.queryset.filter(student=user)
        elif user.role == "company":
            profile = getattr(user, "company_profile", None)
            if not profile:
                raise PermissionDenied("Company profile required.")
            qs = self.queryset.filter(internship__company=profile)
        else:
            raise PermissionDenied("Not allowed.")

        if effective_year and user.role in {"student", "company"}:
            assignment_year_match = InternshipAssignment.objects.filter(
                internship_id=OuterRef("internship_id"),
                enrollment__student_profile__user_id=OuterRef("student_id"),
                enrollment__school_year__code=effective_year,
            )
            qs = qs.filter(Exists(assignment_year_match))

        internship_param = (self.request.query_params.get("internship") or "").strip()
        if internship_param:
            qs = qs.filter(internship_id=internship_param)
        academic_year = (self.request.query_params.get("academic_year") or "").strip()
        if academic_year:
            assignment_year_match = InternshipAssignment.objects.filter(
                internship_id=OuterRef("internship_id"),
                enrollment__student_profile__user_id=OuterRef("student_id"),
                enrollment__school_year__code=academic_year,
            )
            qs = qs.filter(Exists(assignment_year_match))

        status_param = (self.request.query_params.get("status") or "").strip().lower()
        if status_param:
            valid_statuses = {choice[0] for choice in TimesheetEntry.STATUS_CHOICES}
            if status_param in valid_statuses:
                qs = qs.filter(status=status_param)

        course = (self.request.query_params.get("course") or "").strip()
        if course:
            if course.isdigit():
                qs = qs.filter(internship__course_id=int(course))
            else:
                qs = qs.filter(
                    Q(internship__course__code__icontains=course)
                    | Q(internship__course__name__icontains=course)
                )

        company = (self.request.query_params.get("company") or "").strip()
        if company:
            if company.isdigit():
                qs = qs.filter(internship__company_id=int(company))
            else:
                qs = qs.filter(
                    Q(internship__company__uuid__iexact=company)
                    | Q(internship__company__legal_name__icontains=company)
                    | Q(internship__company__trade_name__icontains=company)
                    | Q(internship__company__company_email__icontains=company)
                )

        search = (self.request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(student__email__icontains=search)
                | Q(student__first_name__icontains=search)
                | Q(student__last_name__icontains=search)
                | Q(student__student_profile__details__full_name__icontains=search)
                | Q(student__student_profile__details__student_number__icontains=search)
                | Q(internship__company__legal_name__icontains=search)
                | Q(internship__company__trade_name__icontains=search)
                | Q(internship__company__company_email__icontains=search)
                | Q(internship__course__name__icontains=search)
                | Q(internship__course__code__icontains=search)
                | Q(notes__icontains=search)
            )
        return qs

    def get_permissions(self):
        if self.action in ["approve", "reject"]:
            # Legacy review actions are limited to super-director/admin
            # operators. Course directors use the canonical daily-log review
            # flow instead.
            return [IsAuthenticated(), IsSuperDirector()]
        if self.action in ["submit", "create", "update", "partial_update"]:
            return [IsAuthenticated(), IsStudentUser()]
        return [IsAuthenticated()]

    def _get_accepted_assignment_for_write(self, internship, student, lock: bool = False):
        qs = InternshipAssignment.objects.select_related("enrollment", "enrollment__school_year").filter(
            internship=internship,
            enrollment__student_profile__user=student,
            status=InternshipAssignment.STATUS_ACCEPTED,
        )
        if lock:
            qs = qs.select_for_update()
        assignment = qs.order_by("-proposed_at").first()
        if not assignment or not assignment.enrollment_id:
            raise ValidationError({"assignment": "Atribuição ativa do aluno não encontrada para este estágio."})
        school_year = assignment.enrollment.school_year
        if school_year.status == "closed":
            raise ValidationError({"school_year": "Ano letivo fechado: não é possível registar horas."})
        return assignment

    def perform_create(self, serializer):
        internship = serializer.validated_data["internship"]
        if internship.archived_at:
            raise ConflictError("Archived internships cannot receive timesheets.")
        if internship.status != Internship.STATUS_ACTIVE:
            raise ConflictError("Internship must be active to log hours.")
        if not internship.start_date or not internship.end_date:
            raise ConflictError("Plano final ainda não definido pelo DC.")
        entry_date = serializer.validated_data.get("date")
        if entry_date and (entry_date < internship.start_date or entry_date > internship.end_date):
            raise ConflictError("Data fora do intervalo do plano final.")
        assignment = self._get_accepted_assignment_for_write(
            internship=internship,
            student=self.request.user,
            lock=True,
        )
        serializer.save(
            student=self.request.user,
            academic_year=assignment.enrollment.school_year.code,
            created_by=self.request.user,
            source=TimesheetEntry.SOURCE_STUDENT,
        )

    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        if instance.status != TimesheetEntry.STATUS_DRAFT:
            raise ConflictError("Only draft entries can be edited.")
        return super().update(request, *args, **kwargs)

    def partial_update(self, request, *args, **kwargs):
        instance = self.get_object()
        if instance.status != TimesheetEntry.STATUS_DRAFT:
            raise ConflictError("Only draft entries can be edited.")
        return super().partial_update(request, *args, **kwargs)

    def perform_update(self, serializer):
        instance = serializer.instance
        assignment = self._get_accepted_assignment_for_write(
            internship=instance.internship,
            student=self.request.user,
            lock=False,
        )
        source = instance.source
        if source != TimesheetEntry.SOURCE_SUPER_OVERRIDE:
            source = TimesheetEntry.SOURCE_STUDENT
        serializer.save(
            updated_by=self.request.user,
            source=source,
            academic_year=assignment.enrollment.school_year.code,
        )

    @action(detail=True, methods=["post"], url_path="submit")
    def submit(self, request, pk=None):
        entry = self.get_object()
        if entry.student != request.user:
            raise PermissionDenied("Not allowed.")
        if entry.status != TimesheetEntry.STATUS_DRAFT:
            raise ConflictError("Only draft entries can be submitted.")
        entry.status = TimesheetEntry.STATUS_SUBMITTED
        entry.submitted_at = timezone.now()
        entry.save(update_fields=["status", "submitted_at"])
        domain_audit.log(
            "timesheet_submitted",
            actor=request.user,
            entity=entry,
            metadata={"from_status": TimesheetEntry.STATUS_DRAFT, "to_status": TimesheetEntry.STATUS_SUBMITTED},
        )
        return Response(TimesheetEntrySerializer(entry).data)

    @action(detail=True, methods=["post"], url_path="approve")
    def approve(self, request, pk=None):
        entry = self.get_object()
        if entry.status != TimesheetEntry.STATUS_SUBMITTED:
            raise ConflictError("Only submitted entries can be approved.")
        entry.status = TimesheetEntry.STATUS_APPROVED
        entry.approved_at = timezone.now()
        entry.approved_by = request.user
        entry.rejection_reason = ""
        entry.save(update_fields=["status", "approved_at", "approved_by", "rejection_reason"])
        domain_audit.log(
            "timesheet_approved",
            actor=request.user,
            entity=entry,
            metadata={"from_status": TimesheetEntry.STATUS_SUBMITTED, "to_status": TimesheetEntry.STATUS_APPROVED},
        )
        return Response(TimesheetEntrySerializer(entry).data)

    @action(detail=True, methods=["post"], url_path="reject")
    def reject(self, request, pk=None):
        entry = self.get_object()
        if entry.status != TimesheetEntry.STATUS_SUBMITTED:
            raise ConflictError("Only submitted entries can be rejected.")
        serializer = TimesheetReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        entry.status = TimesheetEntry.STATUS_REJECTED
        entry.rejection_reason = serializer.validated_data.get("rejection_reason") or "Rejected."
        entry.approved_at = None
        entry.approved_by = request.user
        entry.save(update_fields=["status", "rejection_reason", "approved_at", "approved_by"])
        domain_audit.log(
            "timesheet_rejected",
            actor=request.user,
            entity=entry,
            metadata={
                "from_status": TimesheetEntry.STATUS_SUBMITTED,
                "to_status": TimesheetEntry.STATUS_REJECTED,
                "has_reason": bool(entry.rejection_reason),
            },
        )
        return Response(TimesheetEntrySerializer(entry).data)

    @action(detail=False, methods=["get"], url_path="progress")
    def progress(self, request):
        # Legacy compatibility endpoint. Canonical progress now prefers daily-log
        # totals and falls back to historical timesheets only when no daily-log
        # activity exists for the same academic year.
        user = request.user
        acting_context = get_request_acting_context(request, user)
        student = user
        if user.is_staff or acting_context in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}:
            student_id = (request.query_params.get("student_id") or "").strip()
            if student_id:
                student = get_object_or_404(get_user_model(), pk=student_id)
                if acting_context in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT} and not user.is_staff:
                    user_policies.require_student_in_scope(
                        student,
                        user,
                        school_year=(request.query_params.get("academic_year") or "").strip() or None,
                        request=request,
                    )
        elif user.role != "student":
            raise PermissionDenied("Not allowed.")

        if getattr(student, "role", None) != "student":
            raise PermissionDenied("Not allowed.")

        academic_year = (request.query_params.get("academic_year") or "").strip()
        qs = TimesheetEntry.objects.filter(student=student)
        if academic_year:
            qs = qs.filter(academic_year=academic_year)
        daily_log_totals = daily_log_progress_totals_by_year(student)

        totals = (
            qs.values("academic_year")
            .annotate(total_minutes=Sum("total_minutes"))
            .order_by("academic_year")
        )

        profile = getattr(student, "student_profile", None)
        years = {row["academic_year"] or "" for row in totals if row.get("academic_year")}
        if academic_year:
            years.add(academic_year)
        elif profile:
            enrollment_years = StudentEnrollment.objects.filter(student_profile=profile).values_list(
                "school_year__code",
                flat=True,
            )
            years.update(year for year in enrollment_years if year)
            if profile.school_year:
                years.add(profile.school_year)

        requirements = {}
        course_names = {}
        for year in years:
            context = resolve_student_academic_context(profile, year)
            course = context.get("course")
            if not course or not year:
                continue
            req = (
                CourseYearRequirement.objects.filter(course=course, academic_year=year, active=True)
                .order_by("-updated_at")
                .first()
            )
            requirements[year] = int(req.required_minutes) if req else 0
            course_names[year] = course.name

        payload = []
        seen_years = set()
        for row in totals:
            year = row["academic_year"] or ""
            daily_log_total = daily_log_totals.get(year)
            total = int(
                daily_log_total["submitted_minutes"]
                if daily_log_total is not None
                else (row["total_minutes"] or 0)
            )
            required = int(requirements.get(year, 0))
            seen_years.add(year)
            payload.append(
                {
                    "academic_year": year,
                    "total_minutes": total,
                    "required_minutes": required,
                    "remaining_minutes": max(required - total, 0),
                    "course_name": course_names.get(year, ""),
                }
            )

        for year, required in requirements.items():
            if year in seen_years:
                continue
            daily_log_total = daily_log_totals.get(year)
            payload.append(
                {
                    "academic_year": year,
                    "total_minutes": int(daily_log_total["submitted_minutes"] if daily_log_total is not None else 0),
                    "required_minutes": int(required),
                    "remaining_minutes": max(int(required) - int(daily_log_total["submitted_minutes"] if daily_log_total is not None else 0), 0),
                    "course_name": course_names.get(year, ""),
                }
            )

        payload.sort(key=lambda item: item.get("academic_year") or "")

        return Response(payload)


class TimesheetOverrideView(APIView):
    permission_classes = [IsAuthenticated, IsSuperDirector]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "timesheet_review"

    def get_throttles(self):
        if getattr(settings, "DISABLE_THROTTLING", False):
            return []
        return super().get_throttles()

    def post(self, request, student_id):
        student = get_object_or_404(get_user_model(), pk=student_id)
        if getattr(student, "role", None) != "student":
            raise PermissionDenied("Utilizador inválido.")
        requested_year = (request.data.get("academic_year") or "").strip() or None
        user_policies.require_student_in_scope(
            student,
            request.user,
            school_year=requested_year,
            request=request,
        )

        serializer = TimesheetOverrideSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        entry_date = data["date"]
        self._validate_override_date(entry_date)
        academic_year = data.get("academic_year") or infer_academic_year(entry_date)

        internship = self._resolve_internship(
            student,
            data.get("internship"),
            academic_year_code=academic_year,
        )
        if not request.user.is_staff and not user_policies.can_manage_course(
            request.user,
            internship.course_id,
            school_year=academic_year,
            request=request,
        ):
            raise PermissionDenied("Sem permissões para este estágio.")

        if internship.archived_at:
            raise ConflictError("Estágio arquivado.")
        if internship.status != Internship.STATUS_ACTIVE:
            raise ConflictError("Estágio não está ativo.")
        if internship.start_date and entry_date < internship.start_date:
            raise ConflictError("Data fora do intervalo do plano final.")
        if internship.end_date and entry_date > internship.end_date:
            raise ConflictError("Data fora do intervalo do plano final.")

        start_time = data["start_time"]
        end_time = data["end_time"]
        break_minutes = data.get("break_minutes") or 0
        total_minutes = self._compute_minutes(start_time, end_time, break_minutes)

        now = timezone.now()
        entry = TimesheetEntry.objects.filter(
            internship=internship,
            student=student,
            date=entry_date,
        ).first()

        if entry and entry.status == TimesheetEntry.STATUS_APPROVED:
            raise ValidationError({"detail": "Registo já aprovado. Não é possível substituir."})

        if entry:
            entry.start_time = start_time
            entry.end_time = end_time
            entry.break_minutes = break_minutes
            entry.total_minutes = total_minutes
            entry.notes = data.get("notes") or ""
            entry.academic_year = academic_year
            entry.source = TimesheetEntry.SOURCE_SUPER_OVERRIDE
            entry.override_note = data.get("override_note") or ""
            entry.override_at = now
            entry.updated_by = request.user
            entry.save()
        else:
            entry = TimesheetEntry.objects.create(
                internship=internship,
                student=student,
                academic_year=academic_year,
                date=entry_date,
                start_time=start_time,
                end_time=end_time,
                break_minutes=break_minutes,
                total_minutes=total_minutes,
                notes=data.get("notes") or "",
                source=TimesheetEntry.SOURCE_SUPER_OVERRIDE,
                override_note=data.get("override_note") or "",
                override_at=now,
                created_by=request.user,
                updated_by=request.user,
            )
        domain_audit.log(
            "timesheet_overridden",
            actor=request.user,
            entity=entry,
            metadata={"source": TimesheetEntry.SOURCE_SUPER_OVERRIDE},
        )

        return Response(TimesheetEntrySerializer(entry).data, status=status.HTTP_200_OK)

    def _resolve_internship(self, student, internship_id, academic_year_code=None):
        normalized_year = normalize_school_year_code(academic_year_code) if academic_year_code else None
        if internship_id:
            assignment_qs = InternshipAssignment.objects.filter(
                internship_id=internship_id,
                enrollment__student_profile__user=student,
                status=InternshipAssignment.STATUS_ACCEPTED,
            )
            if normalized_year:
                assignment_qs = assignment_qs.filter(enrollment__school_year__code=normalized_year)
            assignment = assignment_qs.select_related("internship").order_by("-proposed_at").first()
            if not assignment:
                raise ValidationError({"internship": "Estágio inválido."})
            return assignment.internship

        assignment_qs = InternshipAssignment.objects.filter(
            enrollment__student_profile__user=student,
            status=InternshipAssignment.STATUS_ACCEPTED,
        )
        if normalized_year:
            assignment_qs = assignment_qs.filter(enrollment__school_year__code=normalized_year)
        assignment = assignment_qs.select_related("internship").order_by("-proposed_at").first()
        if assignment:
            return assignment.internship
        raise ValidationError({"internship": "Aluno sem estágio ativo associado."})

    def _compute_minutes(self, start, end, break_minutes):
        if not start or not end:
            return 0
        start_dt = timezone.datetime.combine(timezone.now().date(), start)
        end_dt = timezone.datetime.combine(timezone.now().date(), end)
        minutes = int((end_dt - start_dt).total_seconds() // 60)
        minutes -= int(break_minutes or 0)
        return max(minutes, 0)

    def _validate_override_date(self, entry_date):
        today = timezone.now().date()
        window_days = getattr(settings, "SUPER_DIRECTOR_TIMESHEET_OVERRIDE_DAYS", 14)
        if entry_date > today:
            raise ValidationError({"date": "Data inválida. Não pode ser futura."})
        if window_days is not None:
            try:
                window_days = int(window_days)
            except (TypeError, ValueError):
                window_days = 14
            earliest = today - timedelta(days=window_days)
            if entry_date < earliest:
                raise ValidationError({"date": "Data fora da janela permitida para correção."})

        current_year = infer_academic_year(today)
        if infer_academic_year(entry_date) != current_year:
            raise ValidationError({"date": "Data fora do ano letivo atual."})


class CourseYearRequirementViewSet(viewsets.ModelViewSet):
    queryset = CourseYearRequirement.objects.select_related("course")
    serializer_class = CourseYearRequirementSerializer
    permission_classes = [IsAuthenticated, IsDirectorOrAdmin]

    def get_queryset(self):
        qs = self.queryset
        course_id = (self.request.query_params.get("course") or "").strip()
        if course_id:
            qs = qs.filter(course_id=course_id)
        academic_year = (self.request.query_params.get("academic_year") or "").strip()
        if academic_year:
            qs = qs.filter(academic_year=academic_year)
        active = (self.request.query_params.get("active") or "").strip().lower()
        if active in {"1", "true", "yes"}:
            qs = qs.filter(active=True)
        elif active in {"0", "false", "no"}:
            qs = qs.filter(active=False)
        return qs


class DocumentTemplateViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    queryset = DocumentTemplate.objects.select_related("course", "school_year", "created_by")
    serializer_class = DocumentTemplateSerializer
    permission_classes = [IsAuthenticated, CanManageDocumentTemplates]
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        qs = self.queryset

        course_id = (self.request.query_params.get("course") or "").strip()
        if course_id:
            qs = qs.filter(Q(course_id=course_id) | Q(course__isnull=True))

        school_year_id = (self.request.query_params.get("school_year") or "").strip()
        if school_year_id:
            qs = qs.filter(Q(school_year_id=school_year_id) | Q(school_year__isnull=True))

        is_active = (self.request.query_params.get("is_active") or "").strip().lower()
        if is_active in {"1", "true", "yes"}:
            qs = qs.filter(is_active=True)
        elif is_active in {"0", "false", "no"}:
            qs = qs.filter(is_active=False)

        return qs.order_by("code", "course_id", "school_year_id", "id")

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class AssignmentDocumentListCreateView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def _get_assignment(self, request, assignment_id):
        queryset = _assignment_documents_visible_assignments_queryset(request)
        return get_object_or_404(queryset, pk=assignment_id)

    def get(self, request, assignment_id=None, *args, **kwargs):
        assignment = self._get_assignment(request, assignment_id)
        queryset = (
            AssignmentDocument.objects.select_related("template", "uploaded_by", "reviewed_by")
            .filter(assignment=assignment)
            .order_by("-created_at", "-id")
        )
        if getattr(request.user, "role", None) == "student":
            queryset = queryset.filter(status=AssignmentDocument.Status.VALIDATED)
        serializer = AssignmentDocumentListSerializer(queryset, many=True, context={"request": request})
        return Response(serializer.data)

    def post(self, request, assignment_id=None, *args, **kwargs):
        _require_assignment_document_create_access(request)
        assignment = self._get_assignment(request, assignment_id)
        serializer = AssignmentDocumentCreateSerializer(
            data=request.data,
            context={"request": request, "assignment": assignment},
        )
        serializer.is_valid(raise_exception=True)
        try:
            document = serializer.save()
        except DjangoValidationError as exc:
            if hasattr(exc, "message_dict"):
                raise ValidationError(exc.message_dict)
            raise ValidationError({"non_field_errors": list(getattr(exc, "messages", [str(exc)]))})
        sync_assignment_notifications(assignment)
        output = AssignmentDocumentListSerializer(document, context={"request": request})
        return Response(output.data, status=status.HTTP_201_CREATED)


class AssignmentFollowUpRecordListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def _get_assignment(self, request, assignment_id):
        return get_object_or_404(_follow_up_visible_assignments_queryset(request), pk=assignment_id)

    def get(self, request, assignment_id=None, *args, **kwargs):
        assignment = self._get_assignment(request, assignment_id)
        queryset = _follow_up_records_queryset_for_request(request).filter(assignment=assignment)
        serializer = InternshipFollowUpRecordSerializer(queryset, many=True, context={"request": request})
        return Response(serializer.data)

    def post(self, request, assignment_id=None, *args, **kwargs):
        _require_follow_up_write_access(request)
        assignment = self._get_assignment(request, assignment_id)
        serializer = InternshipFollowUpRecordSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        record = serializer.save(assignment=assignment, created_by=request.user)
        output = InternshipFollowUpRecordSerializer(record, context={"request": request})
        return Response(output.data, status=status.HTTP_201_CREATED)


class AssignmentFollowUpRecordDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def _get_record(self, request, pk):
        return get_object_or_404(_follow_up_records_queryset_for_request(request), pk=pk)

    def get(self, request, pk=None, *args, **kwargs):
        record = self._get_record(request, pk)
        serializer = InternshipFollowUpRecordSerializer(record, context={"request": request})
        return Response(serializer.data)

    def patch(self, request, pk=None, *args, **kwargs):
        _require_follow_up_write_access(request)
        record = self._get_record(request, pk)
        if record.archived_at:
            raise ValidationError({"detail": "Registos arquivados não podem ser editados."})
        serializer = InternshipFollowUpRecordSerializer(
            record,
            data=request.data,
            partial=True,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        record = serializer.save()
        output = InternshipFollowUpRecordSerializer(record, context={"request": request})
        return Response(output.data)

    def delete(self, request, pk=None, *args, **kwargs):
        _require_follow_up_write_access(request)
        record = self._get_record(request, pk)
        if record.archived_at is None:
            record.archived_at = timezone.now()
            record.archived_by = request.user
            record.archive_reason = ((request.data or {}).get("archive_reason") or "").strip()
            record.save(update_fields=["archived_at", "archived_by", "archive_reason", "updated_at"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class AssignmentDocumentDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def _get_document(self, request, pk):
        assignment_qs = _assignment_documents_visible_assignments_queryset(request)
        queryset = AssignmentDocument.objects.select_related(
            "assignment",
            "assignment__internship",
            "assignment__enrollment__school_year",
            "template",
            "uploaded_by",
            "reviewed_by",
        ).filter(assignment__in=assignment_qs)
        return get_object_or_404(queryset, pk=pk)

    def patch(self, request, pk=None, *args, **kwargs):
        _require_assignment_document_review_access(request)
        document = self._get_document(request, pk)
        serializer = AssignmentDocumentPatchSerializer(document, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        try:
            document = update_assignment_document(
                document=document,
                data=serializer.validated_data,
                actor=request.user,
            )
        except ValueError as exc:
            raise ConflictError(str(exc))
        except DjangoValidationError as exc:
            if hasattr(exc, "message_dict"):
                raise ValidationError(exc.message_dict)
            raise ValidationError({"non_field_errors": list(getattr(exc, "messages", [str(exc)]))})
        sync_assignment_notifications(document.assignment)
        output = AssignmentDocumentListSerializer(document, context={"request": request})
        return Response(output.data)


class AssignmentFinalDailyLogMapPdfView(APIView):
    permission_classes = [IsAuthenticated]

    def _get_assignment(self, request, assignment_id):
        queryset = _final_daily_log_map_visible_assignments_queryset(request)
        return get_object_or_404(
            queryset.select_related(
                "internship",
                "internship__company",
                "internship__course",
                "enrollment",
                "enrollment__course",
                "enrollment__school_year",
                "enrollment__student_profile__user",
                "daily_log",
            ),
            pk=assignment_id,
        )

    def get(self, request, assignment_id=None, *args, **kwargs):
        assignment = self._get_assignment(request, assignment_id)
        try:
            document, _created = get_or_create_assignment_final_daily_log_map_document(
                assignment,
                generated_by=request.user,
            )
        except ValueError as exc:
            raise ConflictError(str(exc))
        domain_audit.log(
            "assignment_final_daily_log_map_downloaded",
            actor=request.user,
            entity=assignment,
            metadata={"assignment_id": str(assignment.id)},
        )
        with document.file.open("rb") as stored_file:
            response = HttpResponse(stored_file.read(), content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="{final_daily_log_map_pdf_filename(assignment)}"'
        return response


class AssignmentFinalEvaluationView(APIView):
    permission_classes = [IsAuthenticated]

    def _get_assignment(self, request, assignment_id):
        queryset = _student_final_evaluation_visible_assignments_queryset(request)
        return get_object_or_404(queryset, pk=assignment_id)

    def _get_finalized_evaluation(self, assignment):
        return get_object_or_404(
            InternshipFinalEvaluation.objects.select_related(
                "assignment",
                "assignment__internship",
                "assignment__internship__company",
                "assignment__internship__course",
                "assignment__enrollment",
                "assignment__enrollment__course",
                "assignment__enrollment__student_profile__user",
                "reviewed_by",
            ),
            assignment=assignment,
            status=InternshipFinalEvaluation.STATUS_FINALIZED,
        )

    def get(self, request, assignment_id=None, *args, **kwargs):
        assignment = self._get_assignment(request, assignment_id)
        evaluation = self._get_finalized_evaluation(assignment)
        return Response(StudentFinalEvaluationSerializer(evaluation, context={"request": request}).data)


class AssignmentFinalEvaluationPdfView(AssignmentFinalEvaluationView):
    def get(self, request, assignment_id=None, *args, **kwargs):
        assignment = self._get_assignment(request, assignment_id)
        evaluation = self._get_finalized_evaluation(assignment)
        response = HttpResponse(build_final_evaluation_pdf(evaluation), content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="{final_evaluation_pdf_filename(assignment)}"'
        return response


def _final_package_safe_filename(name, fallback):
    candidate = get_valid_filename(os.path.basename(str(name or "").strip()))
    candidate = candidate.strip("._")
    if candidate:
        return candidate
    return fallback


def _final_package_unique_path(path, used_paths):
    if path not in used_paths:
        used_paths.add(path)
        return path

    folder, filename = os.path.split(path)
    stem, ext = os.path.splitext(filename)
    counter = 2
    while True:
        candidate_name = f"{stem}_{counter}{ext}"
        candidate = f"{folder}/{candidate_name}" if folder else candidate_name
        if candidate not in used_paths:
            used_paths.add(candidate)
            return candidate
        counter += 1


def _file_field_exists(file_field):
    return bool(
        file_field
        and getattr(file_field, "name", "")
        and file_field.storage.exists(file_field.name)
    )


def _write_file_field_to_zip(zip_file, file_field, archive_path):
    with file_field.open("rb") as source:
        zip_file.writestr(archive_path, source.read())


def _final_package_filename(assignment):
    return f"pacote_final_estagio_{assignment.id}.zip"


class AssignmentFinalPackageView(APIView):
    permission_classes = [IsAuthenticated]

    final_statuses = {
        InternshipAssignment.STATUS_COMPLETED,
        InternshipAssignment.STATUS_CLOSED_EARLY,
    }

    def _get_assignment(self, request, assignment_id):
        queryset = _final_package_visible_assignments_queryset(request)
        return get_object_or_404(
            queryset.select_related(
                "internship",
                "internship__company",
                "internship__course",
                "enrollment",
                "enrollment__course",
                "enrollment__school_year",
                "enrollment__student_profile__user",
                "daily_log",
            ),
            pk=assignment_id,
        )

    def _base_manifest(self, assignment):
        student_user = assignment.enrollment.student_profile.user
        internship = assignment.internship
        course = assignment.enrollment.course or internship.course
        return {
            "assignment_id": str(assignment.id),
            "status": assignment.status,
            "student_name": _student_label(student_user),
            "company": _company_label(internship.company),
            "course": getattr(course, "name", "") or getattr(course, "code", "") or "",
            "dates": {
                "start_date": internship.final_start_date.isoformat() if internship.final_start_date else None,
                "end_date": internship.final_end_date.isoformat() if internship.final_end_date else None,
                "closed_early_at": assignment.closed_early_at.isoformat() if assignment.closed_early_at else None,
                "completed_at": assignment.responded_at.isoformat() if assignment.responded_at else None,
            },
            "generated_at": timezone.now().isoformat(),
            "included_files": [],
        }

    def get(self, request, assignment_id=None, *args, **kwargs):
        assignment = self._get_assignment(request, assignment_id)
        if assignment.status not in self.final_statuses:
            raise ConflictError("O pacote final só está disponível após a conclusão formal do estágio.")

        used_paths = set()
        manifest = self._base_manifest(assignment)
        buffer = BytesIO()

        with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zip_file:
            try:
                final_map_document, _created = get_or_create_assignment_final_daily_log_map_document(
                    assignment,
                    generated_by=request.user,
                )
            except ValueError as exc:
                raise ConflictError(str(exc))

            if _file_field_exists(final_map_document.file):
                archive_path = _final_package_unique_path("estagio/mapa_final.pdf", used_paths)
                _write_file_field_to_zip(zip_file, final_map_document.file, archive_path)
                manifest["included_files"].append({
                    "type": "final_daily_log_map",
                    "path": archive_path,
                    "label": "Mapa Final dos Sumários",
                })

            report = getattr(assignment, "daily_summary_report", None)
            if report and _file_field_exists(report.generated_pdf):
                archive_path = _final_package_unique_path("estagio/relatorio_final.pdf", used_paths)
                _write_file_field_to_zip(zip_file, report.generated_pdf, archive_path)
                manifest["included_files"].append({
                    "type": "daily_summary_report",
                    "path": archive_path,
                    "label": "Relatório/Sumário final",
                    "status": report.status,
                })

            evaluation = getattr(assignment, "final_evaluation", None)
            if evaluation and evaluation.status == InternshipFinalEvaluation.STATUS_FINALIZED:
                archive_path = _final_package_unique_path("estagio/avaliacao_final.pdf", used_paths)
                zip_file.writestr(archive_path, build_final_evaluation_pdf(evaluation))
                manifest["included_files"].append({
                    "type": "final_evaluation",
                    "path": archive_path,
                    "label": "Avaliação Final",
                    "status": evaluation.status,
                    "final_grade": str(evaluation.final_grade),
                })

            documents = (
                AssignmentDocument.objects.select_related("template")
                .filter(assignment=assignment, status=AssignmentDocument.Status.VALIDATED)
                .order_by("uploaded_at", "id")
            )
            for index, document in enumerate(documents, start=1):
                if not _file_field_exists(document.file):
                    continue
                original_name = os.path.basename(document.file.name)
                fallback_name = f"documento_{index}.pdf"
                filename = _final_package_safe_filename(original_name or document.name, fallback_name)
                archive_path = _final_package_unique_path(f"estagio/documentos/{filename}", used_paths)
                _write_file_field_to_zip(zip_file, document.file, archive_path)
                manifest["included_files"].append({
                    "type": "assignment_document",
                    "path": archive_path,
                    "label": document.name,
                    "document_id": document.id,
                    "template_code": getattr(document.template, "code", "") if document.template else "",
                    "template_name": getattr(document.template, "name", "") if document.template else "",
                })

            if not manifest["included_files"]:
                return Response(
                    {"detail": "Ainda não existem documentos disponíveis para download."},
                    status=status.HTTP_404_NOT_FOUND,
                )

            manifest_path = _final_package_unique_path("estagio/manifest.json", used_paths)
            zip_file.writestr(
                manifest_path,
                json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"),
            )

        domain_audit.log(
            "assignment_final_package_downloaded",
            actor=request.user,
            entity=assignment,
            metadata={
                "assignment_id": str(assignment.id),
                "included_file_count": len(manifest["included_files"]),
            },
        )
        response = HttpResponse(buffer.getvalue(), content_type="application/zip")
        response["Content-Disposition"] = f'attachment; filename="{_final_package_filename(assignment)}"'
        return response
