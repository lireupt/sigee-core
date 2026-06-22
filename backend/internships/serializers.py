import math
from pathlib import Path
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db import IntegrityError
from django.db.models import Count, Exists, OuterRef, Q
from django.utils import timezone
import re
from django.db import models
from rest_framework import serializers

from core.security.uploads import (
    DOCUMENT_KIND,
    IMAGE_KIND,
    JPEG_SIGNATURES,
    MAX_UPLOAD_FILE_SIZE,
    OFFICE_DOCUMENT_KIND,
    OLE_SIGNATURE,
    PDF_SIGNATURE,
    PNG_SIGNATURE,
    WEBP_FORMAT_SIGNATURE,
    WEBP_RIFF_SIGNATURE,
    ZIP_SIGNATURES,
    validate_document_upload,
    validate_image_upload,
    validate_logo_upload,
    validate_office_document_upload,
    validate_uploaded_file_signature,
    validate_uploaded_file_size,
)

from users.models import CompanyLocation, CompanyProfile, CompanyTutor, Course, SchoolYear, StudentEnrollment
from users.services.company_course_scopes import (
    company_course_allowed,
    get_company_authorized_course_director_entries,
    get_company_course_entries,
    resolve_company_scope_school_year,
)
from users.services.company_preferences import (
    normalize_requested_course_ids,
    serialize_requested_courses,
    validate_requested_course_ids,
)
from users.services.company_school_year_activation import (
    count_blocking_company_assignments_for_school_year,
    get_company_school_year_activation_payload,
)
from users.services.acting_context import DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT, get_request_acting_context
from users.utils.school_years import ActiveSchoolYearResolutionError, get_active_school_year
from users.utils.school_years import get_effective_school_year
from users.utils.student_identifiers import clean_student_display_name, extract_process_number

from .models import (
    AssignmentDocument,
    AssignmentOperationalResponsibilityHistory,
    DailyLogEntryReopenHistory,
    DocumentTemplate,
    FinalEvaluationPolicy,
    FinalPlanningRevision,
    InternshipOffer,
    InternshipPlacement,
    Internship,
    InternshipAssignment,
    InternshipFollowUpRecord,
    CandidateApplication,
    InternshipDailyLog,
    InternshipDailyLogEntry,
    InternshipDailyLogEvidence,
    InternshipDailySummaryReport,
    InternshipExpectedDayExceptionAttachment,
    InternshipExpectedDayException,
    InternshipExpectedLogDay,
    InternshipFinalEvaluation,
    InternshipScheduleDay,
    TimesheetEntry,
    CourseYearRequirement,
)
from .utils.schedule import (
    get_internship_schedule_days,
    get_total_weekly_expected_hours,
    normalize_schedule_day_payload,
    normalize_weekday_list,
    replace_internship_schedule_days,
)
from .services.expected_day_reconciliation import (
    count_approved_expected_days,
    count_missing_expected_days,
    count_submitted_expected_days,
)
from .services.assignment_closure import ensure_assignment_not_closed
from .services.assignment_completion_checklist import build_assignment_completion_checklist
from .services.expected_day_exceptions import validate_expected_day_allows_daily_log
from .services.progress_metrics import assignment_progress_snapshot, assignment_required_minutes
from .services.planning import get_final_planning_state, get_internship_planning_readiness
from .services.planning import compute_daily_minutes, compute_projected_end_date, compute_remaining_projected_end_date
from .services.daily_summary_reports import (
    get_or_build_daily_summary_report,
    get_daily_summary_report_payload,
)


def _validation_actor_role(user):
    role = getattr(user, "role", "") or ""
    return role or None


def _validation_actor_payload(user):
    if not user:
        return None
    return {
        "id": user.id,
        "full_name": (user.get_full_name() or "").strip() or user.email or "Utilizador",
    }


def _student_process_number(user, details=None):
    profile = getattr(user, "student_profile", None) if user else None
    return (
        getattr(details, "student_number", "")
        or getattr(profile, "student_number", "")
        or extract_process_number(getattr(user, "email", "") if user else "")
    )


def _clean_student_name(user, raw_name, details=None):
    return clean_student_display_name(
        raw_name,
        email=getattr(user, "email", "") if user else "",
        process_number=_student_process_number(user, details),
    )


def _user_display_name(user):
    if not user:
        return ""
    full_name = (user.get_full_name() or "").strip()
    return full_name or getattr(user, "email", "") or getattr(user, "username", "")


COMPANY_STATUS_OUT = {
    CompanyProfile.STATUS_PENDING: "pending_review",
    CompanyProfile.STATUS_APPROVED: "approved",
    CompanyProfile.STATUS_REJECTED: "rejected",
}


class InternshipScheduleDaySerializer(serializers.Serializer):
    weekday = serializers.CharField()
    expected_hours = serializers.DecimalField(max_digits=5, decimal_places=2)
    is_active = serializers.BooleanField(required=False, default=True)

    def validate_weekday(self, value):
        return normalize_weekday_list([value])[0]

    def validate(self, attrs):
        normalized = normalize_schedule_day_payload([attrs])[0]
        attrs["weekday"] = normalized["weekday"]
        attrs["expected_hours"] = normalized["expected_hours"]
        attrs["is_active"] = normalized["is_active"]
        return attrs


class CompanyProfileSerializer(serializers.ModelSerializer):
    LOGO_MAX_FILE_SIZE = 5 * 1024 * 1024
    LOGO_ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".svg"}
    LOGO_ALLOWED_CONTENT_TYPES = {
        "image/jpeg",
        "image/png",
        "image/webp",
        "image/svg+xml",
    }
    LOGO_GENERIC_CONTENT_TYPES = {"", "application/octet-stream"}

    id = serializers.UUIDField(source="uuid", read_only=True)
    numeric_id = serializers.IntegerField(source="pk", read_only=True)
    owner = serializers.PrimaryKeyRelatedField(source="user", read_only=True)
    vat_number = serializers.CharField(source="nif", required=False)
    legal_name = serializers.CharField(required=False, allow_blank=True)
    company_email = serializers.EmailField(required=False, allow_blank=True)
    contact_name = serializers.CharField(required=False, allow_blank=True)
    contact_email = serializers.EmailField(required=False, allow_blank=True)
    name = serializers.CharField(write_only=True, required=False, allow_blank=True)
    email = serializers.EmailField(write_only=True, required=False, allow_blank=True)
    nome_empresa = serializers.CharField(write_only=True, required=False, allow_blank=True)
    status = serializers.SerializerMethodField()
    reviewed_by = serializers.PrimaryKeyRelatedField(source="approved_by", read_only=True)
    reviewed_at = serializers.DateTimeField(source="approved_at", read_only=True)
    activation_status = serializers.CharField(read_only=True)
    access_status = serializers.CharField(read_only=True)
    managed_by = serializers.PrimaryKeyRelatedField(read_only=True)
    managed_by_name = serializers.SerializerMethodField()
    has_account = serializers.SerializerMethodField()
    logo = serializers.FileField(write_only=True, required=False, allow_null=True)
    logo_url = serializers.SerializerMethodField()
    remove_logo = serializers.BooleanField(write_only=True, required=False, default=False)
    courses = serializers.SerializerMethodField()
    requested_courses = serializers.SerializerMethodField()
    requested_course_ids = serializers.ListField(
        child=serializers.IntegerField(),
        required=False,
        allow_empty=True,
        write_only=True,
    )
    requested_areas = serializers.CharField(required=False, allow_blank=True)
    validation_ready = serializers.SerializerMethodField()
    active_school_year_participation = serializers.SerializerMethodField()
    active_in_active_school_year = serializers.SerializerMethodField()
    active_school_year_code = serializers.SerializerMethodField()
    active_in_active_school_year_activated_at = serializers.SerializerMethodField()
    active_assignment_count_in_active_school_year = serializers.SerializerMethodField()
    has_active_assignments_in_active_school_year = serializers.SerializerMethodField()
    authorized_courses_with_directors = serializers.SerializerMethodField()
    tutors_summary = serializers.SerializerMethodField()

    class Meta:
        model = CompanyProfile
        fields = [
            "id",
            "numeric_id",
            "owner",
            "legal_name",
            "trade_name",
            "vat_number",
            "company_email",
            "phone",
            "mobile",
            "website",
            "address_line",
            "postal_code",
            "city",
            "contact_name",
            "contact_role",
            "contact_email",
            "contact_mobile",
            "description",
            "status",
            "activation_status",
            "access_status",
            "managed_by",
            "managed_by_name",
            "has_account",
            "access_activated_at",
            "logo_url",
            "logo",
            "remove_logo",
            "active_in_active_school_year",
            "active_school_year_code",
            "active_in_active_school_year_activated_at",
            "active_assignment_count_in_active_school_year",
            "has_active_assignments_in_active_school_year",
            "authorized_courses_with_directors",
            "uses_tutors",
            "tutors_summary",
            "profile_completed",
            "reviewed_by",
            "reviewed_at",
            "rejection_reason",
            "created_at",
            "updated_at",
            "name",
            "email",
            "nome_empresa",
            "courses",
            "requested_courses",
            "requested_areas",
            "requested_course_ids",
            "validation_ready",
            "active_school_year_participation",
        ]
        read_only_fields = [
            "status",
            "activation_status",
            "access_status",
            "managed_by",
            "managed_by_name",
            "has_account",
            "access_activated_at",
            "logo_url",
            "active_in_active_school_year",
            "active_school_year_code",
            "active_in_active_school_year_activated_at",
            "active_assignment_count_in_active_school_year",
            "has_active_assignments_in_active_school_year",
            "authorized_courses_with_directors",
            "uses_tutors",
            "tutors_summary",
            "profile_completed",
            "reviewed_by",
            "reviewed_at",
            "rejection_reason",
            "created_at",
            "updated_at",
            "courses",
            "requested_courses",
            "validation_ready",
            "active_school_year_participation",
        ]

    def get_status(self, obj):
        return COMPANY_STATUS_OUT.get(obj.status, obj.status)

    def get_managed_by_name(self, obj):
        manager = getattr(obj, "managed_by", None)
        if not manager:
            return ""
        return (manager.get_full_name() or "").strip() or manager.email

    def get_has_account(self, obj):
        return bool(obj.user_id)

    def get_logo_url(self, obj):
        if not getattr(obj, "logo", None):
            return ""
        try:
            url = obj.logo.url
        except ValueError:
            return ""
        request = self.context.get("request")
        return request.build_absolute_uri(url) if request else url

    def get_courses(self, obj):
        request = self.context.get("request")
        school_year = self.context.get("effective_school_year")
        if school_year is None:
            try:
                school_year = resolve_company_scope_school_year(request=request)
            except Exception:
                school_year = None
        return get_company_course_entries(company=obj, school_year=school_year)

    def get_active_school_year_participation(self, obj):
        try:
            school_year = get_active_school_year()
        except ActiveSchoolYearResolutionError:
            school_year = None
        if school_year is None:
            return {"school_year": "", "is_active": False, "activated_at": None}
        payload = get_company_school_year_activation_payload(company=obj, school_year=school_year)
        return {
            "school_year": payload["school_year"],
            "is_active": payload["is_active"],
            "activated_at": payload["activated_at"],
        }

    def get_active_in_active_school_year(self, obj):
        annotated = getattr(obj, "active_in_active_school_year", None)
        if annotated is not None:
            return bool(annotated)
        return bool(self.get_active_school_year_participation(obj).get("is_active"))

    def get_active_school_year_code(self, obj):
        annotated = getattr(obj, "active_school_year_code", None)
        if annotated is not None:
            return annotated or ""
        return self.get_active_school_year_participation(obj).get("school_year", "") or ""

    def get_active_in_active_school_year_activated_at(self, obj):
        annotated = getattr(obj, "active_in_active_school_year_activated_at", None)
        if annotated is not None:
            return annotated
        return self.get_active_school_year_participation(obj).get("activated_at")

    def get_requested_courses(self, obj):
        return serialize_requested_courses(getattr(obj, "requested_course_ids", []) or [])

    def get_validation_ready(self, obj):
        return obj.status == CompanyProfile.STATUS_PENDING and bool(obj.profile_completed)

    def _should_include_active_assignment_warning(self):
        view = self.context.get("view")
        return getattr(view, "action", None) != "list"

    def get_active_assignment_count_in_active_school_year(self, obj):
        if not self._should_include_active_assignment_warning():
            return 0
        try:
            school_year = get_active_school_year()
        except ActiveSchoolYearResolutionError:
            return 0
        return count_blocking_company_assignments_for_school_year(company=obj, school_year=school_year)

    def get_has_active_assignments_in_active_school_year(self, obj):
        return self.get_active_assignment_count_in_active_school_year(obj) > 0

    def get_authorized_courses_with_directors(self, obj):
        if not self._should_include_active_assignment_warning():
            return []
        request = self.context.get("request")
        school_year = self.context.get("effective_school_year")
        if school_year is None:
            try:
                school_year = resolve_company_scope_school_year(request=request)
            except Exception:
                school_year = None
        return get_company_authorized_course_director_entries(company=obj, school_year=school_year)

    def get_tutors_summary(self, obj):
        if not self._should_include_active_assignment_warning():
            return []
        active_statuses = (
            InternshipAssignment.STATUS_PROPOSED,
            InternshipAssignment.STATUS_ACCEPTED,
            InternshipAssignment.STATUS_INTERRUPTION_REQUESTED,
        )
        tutors = (
            CompanyTutor.objects.select_related("user", "default_location")
            .filter(company=obj)
            .annotate(
                active_assignments_count=Count(
                    "user__internship_assignments_as_tutor",
                    filter=Q(user__internship_assignments_as_tutor__status__in=active_statuses),
                    distinct=True,
                )
            )
            .order_by("-is_active", "user__last_name", "user__first_name", "user__email")
        )
        rows = []
        for tutor in tutors:
            full_name = (tutor.user.get_full_name() or "").strip() or tutor.user.email
            rows.append(
                {
                    "id": tutor.id,
                    "user_id": tutor.user_id,
                    "name": full_name,
                    "email": tutor.user.email,
                    "phone": tutor.phone or "",
                    "position": tutor.position or "",
                    "default_location": tutor.default_location_id,
                    "default_location_name": getattr(tutor.default_location, "name", "") or "",
                    "is_active": tutor.is_active,
                    "active_assignments_count": getattr(tutor, "active_assignments_count", 0) or 0,
                }
            )
        return rows

    def validate(self, attrs):
        if any(field in attrs for field in ("status", "approved_by", "approved_at", "rejection_reason")):
            raise serializers.ValidationError("Status fields can only be updated by reviewers.")

        legacy_name = attrs.get("name") or attrs.get("nome_empresa")
        if legacy_name and not attrs.get("legal_name"):
            attrs["legal_name"] = legacy_name
        legacy_email = attrs.get("email")
        if legacy_email and not attrs.get("company_email"):
            attrs["company_email"] = legacy_email

        if not self.instance:
            required_fields = {
                "nif": "vat_number",
                "legal_name": "legal_name",
                "company_email": "company_email",
                "contact_name": "contact_name",
                "contact_email": "contact_email",
            }
            missing = {}
            for field, label in required_fields.items():
                if not attrs.get(field):
                    missing[label] = "This field is required."
            if missing:
                raise serializers.ValidationError(missing)
        else:
            for field in ["legal_name", "company_email", "contact_name", "contact_email"]:
                if field in attrs and not attrs.get(field):
                    raise serializers.ValidationError({field: "This field cannot be blank."})

        if not self.instance and "company_email" not in attrs:
            request = self.context.get("request")
            fallback_email = request.user.email if request and request.user else ""
            if fallback_email:
                attrs["company_email"] = fallback_email
        if "requested_course_ids" in attrs:
            try:
                attrs["requested_course_ids"] = validate_requested_course_ids(
                    normalize_requested_course_ids(attrs.get("requested_course_ids"))
                )
            except ValueError:
                raise serializers.ValidationError(
                    {"requested_course_ids": "Selecione apenas cursos válidos."}
                )
        if "requested_areas" in attrs:
            attrs["requested_areas"] = (attrs.get("requested_areas") or "").strip()
        if attrs.get("remove_logo"):
            attrs["logo"] = None

        if self.instance:
            next_vat_number = attrs.get("nif")
            if next_vat_number is not None and str(next_vat_number).strip() != str(self.instance.nif).strip():
                raise serializers.ValidationError(
                    {"vat_number": "Identificador registado da empresa. Para correção, contacte a escola."}
                )

            next_legal_name = attrs.get("legal_name")
            if next_legal_name is not None and str(next_legal_name).strip() != str(self.instance.legal_name).strip():
                raise serializers.ValidationError(
                    {"legal_name": "Nome legal validado. Alterações exigem revisão da escola."}
                )
        return attrs

    def validate_logo(self, value):
        if not value:
            return value
        # validate_logo_upload runs the full pipeline (size, extension,
        # declared MIME, magic bytes, libmagic real MIME) AND already
        # randomises the filename, so no extra work is needed here.
        return validate_logo_upload(value)

    def create(self, validated_data):
        user = self.context["request"].user
        requested_course_ids = validated_data.pop("requested_course_ids", [])
        requested_areas = validated_data.pop("requested_areas", "")
        validated_data.pop("remove_logo", None)
        validated_data.pop("user", None)
        nome_empresa = validated_data.get("legal_name") or validated_data.get("trade_name") or validated_data.get("nome_empresa")
        if nome_empresa and not validated_data.get("nome_empresa"):
            validated_data["nome_empresa"] = nome_empresa
        if validated_data.get("legal_name") and not validated_data.get("name"):
            validated_data["name"] = validated_data["legal_name"]
        if validated_data.get("company_email") and not validated_data.get("email"):
            validated_data["email"] = validated_data["company_email"]
        return CompanyProfile.objects.create(
            user=user,
            requested_course_ids=requested_course_ids,
            requested_areas=requested_areas,
            **validated_data,
        )

    def update(self, instance, validated_data):
        requested_course_ids = validated_data.pop("requested_course_ids", None)
        requested_areas = validated_data.pop("requested_areas", None)
        remove_logo = bool(validated_data.pop("remove_logo", False))
        next_logo = validated_data.get("logo", serializers.empty)
        previous_logo_name = instance.logo.name if getattr(instance, "logo", None) else ""
        nome_empresa = validated_data.get("legal_name") or validated_data.get("trade_name")
        if nome_empresa and not validated_data.get("nome_empresa"):
            validated_data["nome_empresa"] = nome_empresa
        if validated_data.get("legal_name") and not validated_data.get("name"):
            validated_data["name"] = validated_data["legal_name"]
        if validated_data.get("company_email") and not validated_data.get("email"):
            validated_data["email"] = validated_data["company_email"]
        updated = super().update(instance, validated_data)
        if remove_logo and previous_logo_name:
            instance.logo.storage.delete(previous_logo_name)
        elif next_logo is not serializers.empty and previous_logo_name and previous_logo_name != getattr(updated.logo, "name", ""):
            instance.logo.storage.delete(previous_logo_name)
        dirty_fields = []
        if requested_course_ids is not None and updated.requested_course_ids != requested_course_ids:
            updated.requested_course_ids = requested_course_ids
            dirty_fields.append("requested_course_ids")
        if requested_areas is not None and updated.requested_areas != requested_areas:
            updated.requested_areas = requested_areas
            dirty_fields.append("requested_areas")
        if dirty_fields:
            updated.save(update_fields=dirty_fields + ["updated_at"])
        return updated

    def validate_vat_number(self, value):
        if value is None:
            return value
        if not str(value).strip():
            raise serializers.ValidationError("VAT number cannot be blank.")
        if not value.isdigit() or len(value) != 9:
            raise serializers.ValidationError("VAT number must be a 9 digit number.")
        return value


class DirectorManagedCompanyCreateSerializer(serializers.Serializer):
    legal_name = serializers.CharField(max_length=255)
    vat_number = serializers.CharField(max_length=9)
    company_email = serializers.EmailField()
    phone = serializers.CharField(max_length=50, required=False, allow_blank=True)
    address_line = serializers.CharField(max_length=255, required=False, allow_blank=True)
    contact_name = serializers.CharField(max_length=255)
    contact_email = serializers.EmailField(required=False, allow_blank=True)
    contact_mobile = serializers.CharField(max_length=50, required=False, allow_blank=True)
    course_ids = serializers.ListField(child=serializers.IntegerField(), allow_empty=False)
    school_year = serializers.CharField(required=False, allow_blank=True)
    data_origin = serializers.JSONField(required=False)
    lookup_meta = serializers.JSONField(required=False)

    def validate_vat_number(self, value):
        value = (value or "").strip()
        if not value.isdigit() or len(value) != 9:
            raise serializers.ValidationError("O NIF deve ter 9 dígitos.")
        if CompanyProfile.objects.filter(nif=value).exists():
            raise serializers.ValidationError(
                "Esta empresa já existe na plataforma. Use o lookup por NIF para a localizar "
                "e, se necessário, solicite associação ao seu curso."
            )
        return value

    def validate_company_email(self, value):
        value = (value or "").strip().lower()
        if CompanyProfile.objects.filter(company_email__iexact=value).exists():
            raise serializers.ValidationError("Já existe uma empresa registada com este email.")
        if get_user_model().objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("Já existe uma conta de utilizador com este email.")
        return value

    def validate(self, attrs):
        attrs["legal_name"] = attrs["legal_name"].strip()
        attrs["company_email"] = attrs["company_email"].strip().lower()
        attrs["contact_email"] = (attrs.get("contact_email") or attrs["company_email"]).strip().lower()
        attrs["school_year"] = (attrs.get("school_year") or "").strip()
        attrs["data_origin"] = attrs.get("data_origin") if isinstance(attrs.get("data_origin"), dict) else {}
        attrs["lookup_meta"] = attrs.get("lookup_meta") if isinstance(attrs.get("lookup_meta"), dict) else {}

        course_ids = list(dict.fromkeys(attrs.get("course_ids") or []))
        courses = list(Course.objects.filter(id__in=course_ids, active=True))
        if len(courses) != len(course_ids):
            raise serializers.ValidationError({"course_ids": "Selecione apenas cursos ativos válidos."})
        attrs["courses"] = courses

        if attrs["school_year"]:
            try:
                attrs["school_year_obj"] = SchoolYear.objects.get(code=attrs["school_year"])
            except SchoolYear.DoesNotExist:
                raise serializers.ValidationError({"school_year": "Ano letivo inválido."})
        else:
            try:
                attrs["school_year_obj"] = get_active_school_year()
            except ActiveSchoolYearResolutionError:
                raise serializers.ValidationError({"school_year": "Não existe um ano letivo ativo."})

        return attrs


class CompanyProfileReviewSerializer(serializers.ModelSerializer):
    status = serializers.CharField()

    class Meta:
        model = CompanyProfile
        fields = ["status", "rejection_reason"]

    def validate_status(self, value):
        value = value.lower().strip()
        if value not in {"approved", "rejected"}:
            raise serializers.ValidationError("Status must be approved or rejected.")
        return value

    def update(self, instance, validated_data):
        new_status = validated_data.get("status")
        rejection_reason = (validated_data.get("rejection_reason") or "").strip()
        reviewer = self.context.get("request").user if self.context.get("request") else None

        if instance.status == CompanyProfile.STATUS_APPROVED and new_status == "rejected":
            raise serializers.ValidationError(
                {
                    "detail": (
                        "A conta já foi aprovada. Este fluxo não permite rejeitar uma conta aprovada; "
                        "seria necessário um fluxo próprio de revogação ou suspensão."
                    )
                }
            )

        with transaction.atomic():
            if new_status == "approved":
                instance.status = CompanyProfile.STATUS_APPROVED
                instance.rejection_reason = ""
                instance.approved_at = timezone.now()
                instance.approved_by = reviewer
            else:
                instance.status = CompanyProfile.STATUS_REJECTED
                instance.rejection_reason = rejection_reason or "Rejected by reviewer."
                instance.approved_at = None
                instance.approved_by = None
            instance.save(update_fields=["status", "rejection_reason", "approved_at", "approved_by", "updated_at"])
        return instance


class CompanyProfileActivationSerializer(serializers.ModelSerializer):
    activation_status = serializers.CharField()

    class Meta:
        model = CompanyProfile
        fields = ["activation_status"]

    def validate_activation_status(self, value):
        value = value.lower().strip()
        if value not in {CompanyProfile.ACTIVATION_ACTIVE}:
            raise serializers.ValidationError("Activation status must be active.")
        return value

    def update(self, instance, validated_data):
        instance.activation_status = CompanyProfile.ACTIVATION_ACTIVE
        instance.save(update_fields=["activation_status", "updated_at"])
        return instance


class InternshipOfferSerializer(serializers.ModelSerializer):
    company = serializers.UUIDField(source="company.uuid", read_only=True)
    reviewed_by = serializers.PrimaryKeyRelatedField(read_only=True)
    reviewed_at = serializers.DateTimeField(read_only=True)
    course = serializers.PrimaryKeyRelatedField(queryset=Course.objects.filter(active=True))
    school_year = serializers.PrimaryKeyRelatedField(read_only=True)
    school_year_code = serializers.CharField(source="school_year.code", read_only=True)
    course_name = serializers.CharField(source="course.name", read_only=True)
    course_code = serializers.CharField(source="course.code", read_only=True)
    course_review_required = serializers.BooleanField(read_only=True)

    class Meta:
        model = InternshipOffer
        fields = [
            "id",
            "company",
            "course",
            "school_year",
            "school_year_code",
            "course_name",
            "course_code",
            "course_review_required",
            "title",
            "description",
            "location",
            "vacancies",
            "area",
            "requirements",
            "start_date",
            "end_date",
            "status",
            "reviewed_by",
            "reviewed_at",
            "rejection_reason",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "company",
            "status",
            "reviewed_by",
            "reviewed_at",
            "rejection_reason",
            "created_at",
            "updated_at",
            "course_review_required",
            "school_year",
            "school_year_code",
        ]

    def validate(self, attrs):
        request = self.context.get("request")
        if self.instance and self.instance.status in [InternshipOffer.STATUS_PUBLISHED, InternshipOffer.STATUS_CLOSED]:
            if request and getattr(request.user, "role", None) == "company":
                raise serializers.ValidationError("Published or closed offers cannot be edited.")
        course = attrs.get("course") or getattr(self.instance, "course", None)
        school_year = attrs.get("school_year") or getattr(self.instance, "school_year", None)
        user = request.user if request else None
        profile = getattr(user, "company_profile", None)
        if not school_year and request is not None:
            school_year = get_effective_school_year(request)
        if profile and course and not company_course_allowed(company=profile, course=course, school_year=school_year):
            raise serializers.ValidationError({"course": "Curso não permitido para esta empresa."})
        return attrs

    def validate_vacancies(self, value):
        if value <= 0:
            raise serializers.ValidationError("Vacancies must be greater than zero.")
        return value

    def create(self, validated_data):
        request = self.context.get("request")
        user = request.user
        profile = getattr(user, "company_profile", None)
        if not profile:
            raise serializers.ValidationError("Company profile is required.")
        if profile.status != CompanyProfile.STATUS_APPROVED:
            raise serializers.ValidationError("Company profile must be approved to create offers.")
        if not validated_data.get("school_year") and request is not None:
            validated_data["school_year"] = get_effective_school_year(request)
        course = validated_data.get("course")
        school_year = validated_data.get("school_year")
        if not course:
            raise serializers.ValidationError({"course": "Curso obrigatório."})
        if not company_course_allowed(company=profile, course=course, school_year=school_year):
            raise serializers.ValidationError({"course": "Curso não permitido para esta empresa."})
        return InternshipOffer.objects.create(company=profile, **validated_data)


class InternshipOfferReviewSerializer(serializers.ModelSerializer):
    status = serializers.CharField()

    class Meta:
        model = InternshipOffer
        fields = ["status", "rejection_reason"]

    def validate_status(self, value):
        value = value.lower().strip()
        if value not in {InternshipOffer.STATUS_PUBLISHED, InternshipOffer.STATUS_DRAFT}:
            raise serializers.ValidationError("Status must be published or draft.")
        return value

    def update(self, instance, validated_data):
        new_status = validated_data.get("status")
        rejection_reason = (validated_data.get("rejection_reason") or "").strip()
        reviewer = self.context.get("request").user if self.context.get("request") else None
        with transaction.atomic():
            instance.status = new_status
            instance.reviewed_by = reviewer
            instance.reviewed_at = timezone.now()
            if new_status == InternshipOffer.STATUS_PUBLISHED:
                instance.rejection_reason = ""
            else:
                instance.rejection_reason = rejection_reason or "Returned to draft."
            instance.save(update_fields=["status", "reviewed_by", "reviewed_at", "rejection_reason", "updated_at"])
        return instance


class InternshipPlacementSerializer(serializers.ModelSerializer):
    company = serializers.UUIDField(source="company.uuid", read_only=True)
    created_by = serializers.PrimaryKeyRelatedField(read_only=True)

    class Meta:
        model = InternshipPlacement
        fields = [
            "id",
            "student",
            "offer",
            "company",
            "academic_year",
            "start_date",
            "end_date",
            "status",
            "notes",
            "created_by",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "company", "created_by", "created_at", "updated_at"]

    def validate(self, attrs):
        student = attrs.get("student") or getattr(self.instance, "student", None)
        offer = attrs.get("offer") or getattr(self.instance, "offer", None)
        status_value = attrs.get(
            "status",
            getattr(self.instance, "status", InternshipPlacement.STATUS_PLANNED),
        )

        if student and student.role != "student":
            raise serializers.ValidationError({"student": "Student role required."})

        if offer and offer.status != InternshipOffer.STATUS_PUBLISHED:
            raise serializers.ValidationError({"offer": "Offer must be published."})

        if status_value in [InternshipPlacement.STATUS_PLANNED, InternshipPlacement.STATUS_ACTIVE] and student:
            existing = InternshipPlacement.objects.filter(
                student=student,
                status__in=[InternshipPlacement.STATUS_PLANNED, InternshipPlacement.STATUS_ACTIVE],
            )
            if self.instance:
                existing = existing.exclude(pk=self.instance.pk)
            if existing.exists():
                raise serializers.ValidationError("Student already has an active or planned placement.")

        return attrs

    def create(self, validated_data):
        offer = validated_data["offer"]
        validated_data["company"] = offer.company
        validated_data["created_by"] = self.context.get("request").user
        return super().create(validated_data)


class InternshipPlacementUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = InternshipPlacement
        fields = ["status", "notes", "start_date", "end_date"]

    def validate(self, attrs):
        status = attrs.get("status", self.instance.status)
        if status in [InternshipPlacement.STATUS_PLANNED, InternshipPlacement.STATUS_ACTIVE]:
            existing = InternshipPlacement.objects.filter(
                student=self.instance.student,
                status__in=[InternshipPlacement.STATUS_PLANNED, InternshipPlacement.STATUS_ACTIVE],
            ).exclude(pk=self.instance.pk)
            if existing.exists():
                raise serializers.ValidationError("Student already has an active or planned placement.")
        return attrs


class FinalPlanningRevisionSerializer(serializers.ModelSerializer):
    changed_by_name = serializers.SerializerMethodField()
    changed_by_email = serializers.EmailField(source="changed_by.email", read_only=True, default="")
    changed_fields = serializers.SerializerMethodField()

    class Meta:
        model = FinalPlanningRevision
        fields = [
            "id",
            "revision_number",
            "changed_by",
            "changed_by_name",
            "changed_by_email",
            "changed_at",
            "reason",
            "previous_values",
            "new_values",
            "changed_fields",
        ]
        read_only_fields = fields

    def get_changed_by_name(self, obj):
        return _user_display_name(getattr(obj, "changed_by", None))

    def get_changed_fields(self, obj):
        previous_values = obj.previous_values or {}
        new_values = obj.new_values or {}
        return [
            field
            for field, previous in previous_values.items()
            if previous != new_values.get(field)
        ]


class InternshipSerializer(serializers.ModelSerializer):
    company = serializers.UUIDField(source="company.uuid", read_only=True)
    company_name = serializers.CharField(source="company.name", read_only=True)
    company_legal_name = serializers.CharField(source="company.legal_name", read_only=True)
    course = serializers.PrimaryKeyRelatedField(read_only=True)
    school_year = serializers.PrimaryKeyRelatedField(read_only=True)
    school_year_code = serializers.CharField(source="school_year.code", read_only=True)
    course_name = serializers.CharField(source="course.name", read_only=True)
    course_code = serializers.CharField(source="course.code", read_only=True)
    course_review_required = serializers.BooleanField(read_only=True)
    created_by = serializers.PrimaryKeyRelatedField(read_only=True)
    created_by_name = serializers.SerializerMethodField()
    created_by_email = serializers.EmailField(source="created_by.email", read_only=True, default="")
    created_by_role = serializers.CharField(source="created_by.role", read_only=True, default="")
    created_by_me = serializers.SerializerMethodField()
    can_edit = serializers.SerializerMethodField()
    can_submit = serializers.SerializerMethodField()
    updated_by = serializers.PrimaryKeyRelatedField(read_only=True)
    planned_total_minutes = serializers.SerializerMethodField()
    planned_total_hours = serializers.SerializerMethodField()
    actual_total_minutes = serializers.SerializerMethodField()
    actual_total_hours = serializers.SerializerMethodField()
    delta_minutes = serializers.SerializerMethodField()
    delta_hours = serializers.SerializerMethodField()
    suggested_start_date = serializers.DateField(read_only=True)
    suggested_end_date = serializers.DateField(read_only=True)
    suggested_notes = serializers.CharField(source="schedule_notes", read_only=True)
    suggested_weekdays = serializers.SerializerMethodField()
    final_weekdays = serializers.SerializerMethodField()
    suggested_days = serializers.SerializerMethodField()
    final_days = serializers.SerializerMethodField()
    suggested_total_weekly_hours = serializers.SerializerMethodField()
    final_total_weekly_hours = serializers.SerializerMethodField()
    suggested_days_per_week = serializers.SerializerMethodField()
    suggested_weekly_minutes = serializers.SerializerMethodField()
    estimated_workdays_needed = serializers.SerializerMethodField()
    estimated_end_date = serializers.SerializerMethodField()
    planning_readiness = serializers.SerializerMethodField()
    final_planning_approved_by_name = serializers.SerializerMethodField()
    final_planning_last_changed_by_name = serializers.SerializerMethodField()
    final_planning_revisions = FinalPlanningRevisionSerializer(many=True, read_only=True)
    total_vagas = serializers.SerializerMethodField()
    vagas_ocupadas = serializers.SerializerMethodField()
    vagas_disponiveis = serializers.SerializerMethodField()

    class Meta:
        model = Internship
        fields = [
            "id",
            "company",
            "company_name",
            "company_legal_name",
            "course",
            "school_year",
            "school_year_code",
            "course_name",
            "course_code",
            "course_review_required",
            "title",
            "description",
            "location",
            "start_date",
            "end_date",
            "suggested_weekdays",
            "suggested_start_date",
            "suggested_end_date",
            "suggested_time_start",
            "suggested_time_end",
            "suggested_break_minutes",
            "suggested_total_minutes",
            "suggested_daily_minutes",
            "suggested_notes",
            "suggested_days",
            "suggested_total_weekly_hours",
            "schedule_notes",
            "required_total_minutes",
            "planned_start_date",
            "final_start_date",
            "final_end_date",
            "final_weekdays",
            "final_days",
            "final_total_weekly_hours",
            "final_time_start",
            "final_time_end",
            "final_break_minutes",
            "final_total_minutes",
            "final_planning_locked",
            "final_planning_approved_at",
            "final_planning_approved_by",
            "final_planning_approved_by_name",
            "final_planning_last_changed_at",
            "final_planning_last_changed_by",
            "final_planning_last_changed_by_name",
            "final_planning_revisions",
            "finalized_by",
            "finalized_at",
            "required_skills",
            "slots",
            "total_vagas",
            "vagas_ocupadas",
            "vagas_disponiveis",
            "status",
            "submitted_at",
            "reviewed_at",
            "approved_at",
            "rejected_at",
            "activated_at",
            "completed_at",
            "archived_at",
            "created_by",
            "created_by_name",
            "created_by_email",
            "created_by_role",
            "created_by_me",
            "created_on_behalf_of_company",
            "created_by_context",
            "source",
            "can_edit",
            "can_submit",
            "updated_by",
            "rejection_reason",
            "created_at",
            "updated_at",
            "suggested_start_date",
            "suggested_end_date",
            "suggested_notes",
            "suggested_days",
            "final_days",
            "suggested_total_weekly_hours",
            "final_total_weekly_hours",
            "planned_total_minutes",
            "planned_total_hours",
            "actual_total_minutes",
            "actual_total_hours",
            "delta_minutes",
            "delta_hours",
            "suggested_days_per_week",
            "suggested_weekly_minutes",
            "estimated_workdays_needed",
            "estimated_end_date",
            "planning_readiness",
            "final_planning_approved_by_name",
            "final_planning_last_changed_by_name",
            "final_planning_revisions",
        ]
        read_only_fields = [
            "id",
            "company",
            "course",
            "school_year",
            "school_year_code",
            "course_name",
            "course_code",
            "course_review_required",
            "status",
            "submitted_at",
            "reviewed_at",
            "approved_at",
            "rejected_at",
            "activated_at",
            "completed_at",
            "archived_at",
            "created_by",
            "created_by_me",
            "created_on_behalf_of_company",
            "created_by_context",
            "source",
            "can_edit",
            "can_submit",
            "updated_by",
            "rejection_reason",
            "created_at",
            "updated_at",
            "final_planning_locked",
            "final_planning_approved_at",
            "final_planning_approved_by",
            "final_planning_approved_by_name",
            "final_planning_last_changed_at",
            "final_planning_last_changed_by",
            "final_planning_last_changed_by_name",
            "final_planning_revisions",
            "planned_total_minutes",
            "planned_total_hours",
            "actual_total_minutes",
            "actual_total_hours",
            "delta_minutes",
            "delta_hours",
            "suggested_daily_minutes",
            "suggested_days_per_week",
            "suggested_weekly_minutes",
            "estimated_workdays_needed",
            "estimated_end_date",
            "planning_readiness",
            "total_vagas",
            "vagas_ocupadas",
            "vagas_disponiveis",
        ]

    def get_total_vagas(self, obj):
        return obj.slots or 0

    def get_vagas_ocupadas(self, obj):
        return obj.occupied_slots()

    def get_vagas_disponiveis(self, obj):
        return obj.available_slots()

    def get_planned_total_minutes(self, obj):
        return obj.final_total_minutes or 0

    def get_created_by_name(self, obj):
        user = getattr(obj, "created_by", None)
        if not user:
            return ""
        name = (user.get_full_name() or "").strip()
        return name or getattr(user, "email", "") or getattr(user, "username", "")

    def get_created_by_me(self, obj):
        request = self.context.get("request")
        user = getattr(request, "user", None) if request else None
        return bool(user and getattr(user, "is_authenticated", False) and obj.created_by_id == user.id)

    def _user_can_mutate_draft(self, obj):
        if obj.status != Internship.STATUS_DRAFT:
            return False
        request = self.context.get("request")
        user = getattr(request, "user", None) if request else None
        if not user or not getattr(user, "is_authenticated", False):
            return False
        if getattr(user, "role", None) == "company":
            profile = getattr(user, "company_profile", None)
            return bool(profile and profile.id == obj.company_id)
        if getattr(user, "role", None) == "company_tutor":
            try:
                tutor_profile = user.company_tutor
            except CompanyTutor.DoesNotExist:
                return False
            return bool(
                tutor_profile.is_active
                and tutor_profile.company_id == obj.company_id
                and obj.created_by_id == user.id
            )
        return False

    def get_can_edit(self, obj):
        return self._user_can_mutate_draft(obj)

    def get_can_submit(self, obj):
        return self._user_can_mutate_draft(obj)

    def get_planned_total_hours(self, obj):
        minutes = self.get_planned_total_minutes(obj)
        return round(minutes / 60, 2) if minutes else 0

    def get_actual_total_minutes(self, obj):
        qs = obj.timesheets.filter(status=TimesheetEntry.STATUS_APPROVED)
        total = qs.aggregate(models.Sum("total_minutes")).get("total_minutes__sum") or 0
        return total

    def get_actual_total_hours(self, obj):
        minutes = self.get_actual_total_minutes(obj)
        return round(minutes / 60, 2) if minutes else 0

    def get_delta_minutes(self, obj):
        return self.get_actual_total_minutes(obj) - self.get_planned_total_minutes(obj)

    def get_delta_hours(self, obj):
        return round(self.get_delta_minutes(obj) / 60, 2)

    def get_suggested_days_per_week(self, obj):
        return len([item for item in self.get_suggested_days(obj) if item.get("is_active")])

    def get_suggested_weekdays(self, obj):
        days = self.get_suggested_days(obj)
        if days:
            return [item["weekday"] for item in days if item.get("is_active")]
        return normalize_weekday_list(obj.suggested_weekdays or [])

    def get_final_weekdays(self, obj):
        days = self.get_final_days(obj)
        if days:
            return [item["weekday"] for item in days if item.get("is_active")]
        return normalize_weekday_list(obj.final_weekdays or [])

    def get_suggested_days(self, obj):
        return get_internship_schedule_days(obj, InternshipScheduleDay.PHASE_SUGGESTED)

    def get_final_days(self, obj):
        return get_internship_schedule_days(obj, InternshipScheduleDay.PHASE_FINAL)

    def get_suggested_total_weekly_hours(self, obj):
        return get_total_weekly_expected_hours(obj, InternshipScheduleDay.PHASE_SUGGESTED)

    def get_final_total_weekly_hours(self, obj):
        return get_total_weekly_expected_hours(obj, InternshipScheduleDay.PHASE_FINAL)

    def get_suggested_weekly_minutes(self, obj):
        weekly_hours = self.get_suggested_total_weekly_hours(obj)
        if weekly_hours:
            return int(round(weekly_hours * 60))
        daily = obj.suggested_daily_minutes or 0
        return daily * self.get_suggested_days_per_week(obj)

    def get_estimated_workdays_needed(self, obj):
        daily = obj.suggested_daily_minutes or 0
        required = obj.required_total_minutes or 0
        if daily <= 0 or required <= 0:
            return None
        return int(math.ceil(required / daily))

    def get_estimated_end_date(self, obj):
        workdays_needed = self.get_estimated_workdays_needed(obj)
        if not workdays_needed or not obj.planned_start_date:
            return None
        weekdays = self.get_suggested_weekdays(obj)
        if not weekdays:
            return None
        weekday_map = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
        allowed = {weekday_map.get(day) for day in weekdays if day in weekday_map}
        if not allowed:
            return None
        current = obj.planned_start_date + timezone.timedelta(days=1)
        counted = 0
        while True:
            if current.weekday() in allowed:
                counted += 1
                if counted >= workdays_needed:
                    return current.isoformat()
            current = current + timezone.timedelta(days=1)

    def get_planning_readiness(self, obj):
        return get_internship_planning_readiness(internship=obj)

    def get_final_planning_approved_by_name(self, obj):
        return _user_display_name(getattr(obj, "final_planning_approved_by", None))

    def get_final_planning_last_changed_by_name(self, obj):
        return _user_display_name(getattr(obj, "final_planning_last_changed_by", None))


class InternshipCreateUpdateSerializer(serializers.ModelSerializer):
    course = serializers.PrimaryKeyRelatedField(queryset=Course.objects.filter(active=True))
    suggested_notes = serializers.CharField(source="schedule_notes", required=False, allow_blank=True)
    suggested_days = InternshipScheduleDaySerializer(many=True, required=False)

    class Meta:
        model = Internship
        fields = [
            "course",
            "title",
            "description",
            "location",
            "suggested_start_date",
            "suggested_end_date",
            "suggested_weekdays",
            "suggested_days",
            "suggested_time_start",
            "suggested_time_end",
            "suggested_break_minutes",
            "suggested_total_minutes",
            "suggested_daily_minutes",
            "suggested_notes",
            "schedule_notes",
            "required_skills",
            "slots",
        ]
        extra_kwargs = {
            "suggested_daily_minutes": {"read_only": True},
        }

    def _compute_daily_minutes(self, time_start, time_end, break_minutes):
        if not time_start or not time_end:
            return 0
        start_dt = timezone.datetime.combine(timezone.now().date(), time_start)
        end_dt = timezone.datetime.combine(timezone.now().date(), time_end)
        minutes = int((end_dt - start_dt).total_seconds() // 60)
        minutes -= int(break_minutes or 0)
        return max(minutes, 0)

    def _company_profile_for_actor(self):
        context_profile = self.context.get("proposal_company")
        if context_profile is not None:
            return context_profile
        request = self.context.get("request")
        user = request.user if request else None
        if not user or not getattr(user, "is_authenticated", False):
            return None
        if getattr(user, "role", None) == "company":
            return getattr(user, "company_profile", None)
        if getattr(user, "role", None) == "company_tutor":
            try:
                tutor_profile = user.company_tutor
            except CompanyTutor.DoesNotExist:
                raise serializers.ValidationError("Perfil de tutor não encontrado.")
            if not tutor_profile.is_active:
                raise serializers.ValidationError("Tutor inativo não pode criar propostas.")
            return tutor_profile.company
        return None

    def validate_slots(self, value):
        if value <= 0:
            raise serializers.ValidationError("Slots must be greater than zero.")
        return value

    def validate(self, attrs):
        if self.instance and self.instance.archived_at:
            raise serializers.ValidationError("Archived internships cannot be edited.")
        if self.instance and self.instance.status != Internship.STATUS_DRAFT:
            raise serializers.ValidationError("Only draft internships can be edited.")
        if "start_date" in attrs or "end_date" in attrs:
            raise serializers.ValidationError({"detail": "Campo não permitido."})

        if "location" in attrs and not attrs.get("location"):
            raise serializers.ValidationError({"location": "Obrigatório."})
        if not attrs.get("location") and not (self.instance and self.instance.location):
            raise serializers.ValidationError({"location": "Obrigatório."})

        weekdays = attrs.get("suggested_weekdays")
        schedule_days = attrs.get("suggested_days")
        time_start = attrs.get("suggested_time_start")
        time_end = attrs.get("suggested_time_end")
        break_minutes = attrs.get("suggested_break_minutes")
        total_minutes = attrs.get("suggested_total_minutes")
        if self.instance:
            weekdays = weekdays if weekdays is not None else self.instance.suggested_weekdays
            schedule_days = schedule_days if schedule_days is not None else get_internship_schedule_days(
                self.instance,
                InternshipScheduleDay.PHASE_SUGGESTED,
            )
            time_start = time_start if time_start is not None else self.instance.suggested_time_start
            time_end = time_end if time_end is not None else self.instance.suggested_time_end
            break_minutes = break_minutes if break_minutes is not None else self.instance.suggested_break_minutes
            total_minutes = total_minutes if total_minutes is not None else self.instance.suggested_total_minutes

        if schedule_days:
            attrs["suggested_days"] = normalize_schedule_day_payload(schedule_days)
            attrs["suggested_weekdays"] = [item["weekday"] for item in attrs["suggested_days"] if item["is_active"]]
            weekdays = attrs["suggested_weekdays"]
        else:
            weekdays = normalize_weekday_list(weekdays or [])
            attrs["suggested_weekdays"] = weekdays

        if not weekdays or len(weekdays) == 0:
            raise serializers.ValidationError({"suggested_weekdays": "Selecione pelo menos um dia."})

        using_legacy_uniform_schedule = any(value is not None for value in [time_start, time_end, total_minutes]) or (
            "suggested_break_minutes" in attrs
        )
        if using_legacy_uniform_schedule:
            if not time_start:
                raise serializers.ValidationError({"suggested_time_start": "Obrigatório."})
            if not time_end:
                raise serializers.ValidationError({"suggested_time_end": "Obrigatório."})
            if time_start and time_end and time_start >= time_end:
                raise serializers.ValidationError({"suggested_time_end": "End time must be after start time."})
            if break_minutes is None:
                raise serializers.ValidationError({"suggested_break_minutes": "Obrigatório."})
            if break_minutes < 0:
                raise serializers.ValidationError({"suggested_break_minutes": "Valor inválido."})
            if time_start and time_end:
                duration = self._compute_daily_minutes(time_start, time_end, 0)
                if break_minutes >= duration:
                    raise serializers.ValidationError({"suggested_break_minutes": "Pausa deve ser menor que o periodo de trabalho."})
        if total_minutes is not None and total_minutes <= 0:
            raise serializers.ValidationError({"suggested_total_minutes": "Deve ser maior que 0."})

        course = attrs.get("course") or getattr(self.instance, "course", None)
        if not course:
            raise serializers.ValidationError({"course": "Curso obrigatório."})

        request = self.context.get("request")
        user = request.user if request else None
        profile = self._company_profile_for_actor()
        school_year = attrs.get("school_year") or getattr(self.instance, "school_year", None)
        if not school_year and request is not None:
            school_year = get_effective_school_year(request)
        if profile and course:
            if not company_course_allowed(company=profile, course=course, school_year=school_year):
                raise serializers.ValidationError({"course": "Curso não permitido para esta empresa."})
        return attrs

    def create(self, validated_data):
        request = self.context.get("request")
        user = request.user if request else None
        profile = self._company_profile_for_actor()
        suggested_days = validated_data.pop("suggested_days", None)
        if not profile:
            raise serializers.ValidationError("Company profile is required.")
        if profile.status != CompanyProfile.STATUS_APPROVED:
            raise serializers.ValidationError("Company profile must be approved to create internships.")
        if not validated_data.get("school_year") and request is not None:
            validated_data["school_year"] = get_effective_school_year(request)
        time_start = validated_data.get("suggested_time_start")
        time_end = validated_data.get("suggested_time_end")
        break_minutes = validated_data.get("suggested_break_minutes") or 0
        if time_start and time_end and validated_data.get("suggested_total_minutes") is None:
            start_dt = timezone.datetime.combine(timezone.now().date(), time_start)
            end_dt = timezone.datetime.combine(timezone.now().date(), time_end)
            minutes = int((end_dt - start_dt).total_seconds() // 60) - int(break_minutes)
            validated_data["suggested_total_minutes"] = max(minutes, 0)
        validated_data["suggested_daily_minutes"] = self._compute_daily_minutes(
            time_start, time_end, break_minutes
        )
        source = self.context.get("proposal_source")
        if not source:
            if getattr(user, "role", None) == "company_tutor":
                source = Internship.SOURCE_COMPANY_TUTOR_CREATED
            else:
                source = Internship.SOURCE_COMPANY_CREATED
        status_defaults = {}
        if (
            self.context.get("created_on_behalf_of_company")
            and source in {Internship.SOURCE_DIRECTOR_CREATED, Internship.SOURCE_SUPER_DIRECTOR_CREATED}
        ):
            now = timezone.now()
            status_defaults = {
                "status": Internship.STATUS_APPROVED,
                "submitted_at": now,
                "reviewed_at": now,
                "approved_at": now,
            }
        internship = Internship.objects.create(
            company=profile,
            created_by=user,
            updated_by=user,
            created_on_behalf_of_company=bool(self.context.get("created_on_behalf_of_company")),
            created_by_context=(self.context.get("created_by_context") or ""),
            source=source,
            **status_defaults,
            **validated_data,
        )
        if suggested_days is not None:
            replace_internship_schedule_days(internship, InternshipScheduleDay.PHASE_SUGGESTED, suggested_days)
        return internship

    def update(self, instance, validated_data):
        suggested_days = validated_data.pop("suggested_days", None)
        time_start = validated_data.get("suggested_time_start", instance.suggested_time_start)
        time_end = validated_data.get("suggested_time_end", instance.suggested_time_end)
        break_minutes = validated_data.get("suggested_break_minutes", instance.suggested_break_minutes) or 0
        if time_start and time_end and validated_data.get("suggested_total_minutes") is None:
            start_dt = timezone.datetime.combine(timezone.now().date(), time_start)
            end_dt = timezone.datetime.combine(timezone.now().date(), time_end)
            minutes = int((end_dt - start_dt).total_seconds() // 60) - int(break_minutes)
            validated_data["suggested_total_minutes"] = max(minutes, 0)
        validated_data["suggested_daily_minutes"] = self._compute_daily_minutes(
            time_start, time_end, break_minutes
        )
        user = self.context.get("request").user if self.context.get("request") else None
        instance.updated_by = user
        instance = super().update(instance, validated_data)
        if suggested_days is not None:
            replace_internship_schedule_days(instance, InternshipScheduleDay.PHASE_SUGGESTED, suggested_days)
        return instance


class SchoolManagedAssignmentCreateSerializer(serializers.Serializer):
    """Create a school-managed internship opportunity, optionally placing a student.

    The DC / Super DC uses this to register an operational opportunity for a
    company without going through draft/submission. The student is optional —
    if omitted the opportunity is created and stays available for a later
    placement. The tutor is never set here; tutors are attached through the
    dedicated tutor-assignment flow on the assignment itself.
    """

    course = serializers.PrimaryKeyRelatedField(queryset=Course.objects.filter(active=True))
    student_id = serializers.PrimaryKeyRelatedField(
        queryset=get_user_model().objects.all(),
        source="student",
        required=False,
        allow_null=True,
    )
    title = serializers.CharField(max_length=255, trim_whitespace=True)
    description = serializers.CharField(trim_whitespace=True)
    location = serializers.CharField(max_length=255, required=False, allow_blank=True, trim_whitespace=True)
    company_location = serializers.PrimaryKeyRelatedField(
        queryset=CompanyLocation.objects.select_related("company").all(),
        required=False,
        allow_null=True,
    )
    slots = serializers.IntegerField(required=False, min_value=1, default=1)
    final_start_date = serializers.DateField()
    final_end_date = serializers.DateField()
    final_weekdays = serializers.ListField(
        child=serializers.CharField(),
        required=False,
        allow_empty=False,
    )
    final_days = InternshipScheduleDaySerializer(many=True)
    final_time_start = serializers.TimeField()
    final_time_end = serializers.TimeField()
    final_break_minutes = serializers.IntegerField(min_value=0, default=0)
    required_total_minutes = serializers.IntegerField(required=False, min_value=1, allow_null=True)
    note = serializers.CharField(required=False, allow_blank=True, allow_null=True, trim_whitespace=True)

    def validate_student(self, value):
        if value is None:
            return None
        if getattr(value, "role", None) != "student":
            raise serializers.ValidationError("Aluno inválido.")
        return value

    def validate(self, attrs):
        if attrs["final_start_date"] > attrs["final_end_date"]:
            raise serializers.ValidationError({"final_end_date": "A data fim deve ser posterior ou igual à data início."})
        if attrs["final_time_start"] >= attrs["final_time_end"]:
            raise serializers.ValidationError({"final_time_end": "A hora fim deve ser posterior à hora início."})

        duration = compute_daily_minutes(
            time_start=attrs["final_time_start"],
            time_end=attrs["final_time_end"],
            break_minutes=0,
        )
        break_minutes = int(attrs.get("final_break_minutes") or 0)
        if break_minutes >= duration:
            raise serializers.ValidationError({"final_break_minutes": "A pausa deve ser menor que o período de trabalho."})

        final_days = normalize_schedule_day_payload(attrs.get("final_days") or [])
        active_weekdays = [item["weekday"] for item in final_days if item["is_active"]]
        if not active_weekdays:
            raise serializers.ValidationError({"final_days": "Selecione pelo menos um dia."})
        explicit_weekdays = normalize_weekday_list(attrs.get("final_weekdays") or active_weekdays)
        if set(explicit_weekdays) != set(active_weekdays):
            explicit_weekdays = active_weekdays
        attrs["final_days"] = final_days
        attrs["final_weekdays"] = explicit_weekdays
        return attrs


class SchoolInternshipAssignStudentSerializer(serializers.Serializer):
    """Place a student on an existing school-managed internship opportunity."""

    student_id = serializers.PrimaryKeyRelatedField(
        queryset=get_user_model().objects.all(),
        source="student",
    )
    company_location = serializers.PrimaryKeyRelatedField(
        queryset=CompanyLocation.objects.select_related("company").all(),
        required=False,
        allow_null=True,
    )
    note = serializers.CharField(required=False, allow_blank=True, allow_null=True, trim_whitespace=True)

    def validate_student(self, value):
        if getattr(value, "role", None) != "student":
            raise serializers.ValidationError("Aluno inválido.")
        return value


class SchoolInternshipOpportunityUpdateSerializer(SchoolManagedAssignmentCreateSerializer):
    explicit_edit = serializers.BooleanField(required=False, default=False, write_only=True)
    reason = serializers.CharField(required=False, allow_blank=True, trim_whitespace=True, write_only=True)
    student_id = None
    note = None


class InternshipReviewSerializer(serializers.Serializer):
    status = serializers.CharField()
    rejection_reason = serializers.CharField(required=False, allow_blank=True, allow_null=True)

    def validate_status(self, value):
        value = value.lower().strip()
        if value not in {"approved", "rejected"}:
            raise serializers.ValidationError("Status must be approved or rejected.")
        return value

    def validate(self, attrs):
        if attrs.get("status") == "rejected":
            reason = (attrs.get("rejection_reason") or "").strip()
            if not reason:
                raise serializers.ValidationError({"rejection_reason": "This field is required."})
        return attrs


class InternshipAssignSerializer(serializers.Serializer):
    student_id = serializers.PrimaryKeyRelatedField(queryset=get_user_model().objects.all(), source="student")
    company_tutor = serializers.PrimaryKeyRelatedField(
        queryset=CompanyTutor.objects.select_related("user", "company").all(),
        required=False,
        allow_null=True,
    )
    note = serializers.CharField(required=False, allow_blank=True, allow_null=True)

    def validate_student(self, value):
        if getattr(value, "role", None) != "student":
            raise serializers.ValidationError("Student role required.")
        return value


class AssignmentWriteSerializer(serializers.Serializer):
    application_id = serializers.PrimaryKeyRelatedField(
        queryset=CandidateApplication.objects.select_related("internship_offer", "school_year", "student"),
        source="application",
        required=False,
        allow_null=True,
    )
    internship_id = serializers.PrimaryKeyRelatedField(
        queryset=Internship.objects.select_related("company", "course"),
        source="internship",
        required=False,
        allow_null=True,
    )
    student_id = serializers.PrimaryKeyRelatedField(
        queryset=get_user_model().objects.all(),
        source="student",
        required=False,
        allow_null=True,
    )
    company_tutor = serializers.PrimaryKeyRelatedField(
        queryset=CompanyTutor.objects.select_related("user", "company").all(),
        required=False,
        allow_null=True,
    )
    note = serializers.CharField(required=False, allow_blank=True, allow_null=True)

    def validate_student(self, value):
        if getattr(value, "role", None) != "student":
            raise serializers.ValidationError("Student role required.")
        return value

    def validate(self, attrs):
        application = attrs.get("application")
        internship = attrs.get("internship")
        student = attrs.get("student")
        if application:
            attrs["internship"] = application.internship_offer
            attrs["student"] = application.student
            return attrs
        if not internship or not student:
            raise serializers.ValidationError("internship_id and student_id are required.")
        return attrs


class AssignmentStatusUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=[
            (InternshipAssignment.STATUS_ACCEPTED, InternshipAssignment.STATUS_ACCEPTED),
            (InternshipAssignment.STATUS_INTERRUPTED, InternshipAssignment.STATUS_INTERRUPTED),
            (InternshipAssignment.STATUS_COMPLETED, InternshipAssignment.STATUS_COMPLETED),
            (InternshipAssignment.STATUS_DECLINED, InternshipAssignment.STATUS_DECLINED),
            (InternshipAssignment.STATUS_CANCELLED, InternshipAssignment.STATUS_CANCELLED),
        ]
    )
    note = serializers.CharField(required=False, allow_blank=True, allow_null=True)


class AssignmentCloseEarlySerializer(serializers.Serializer):
    reason = serializers.CharField(required=True, allow_blank=False, trim_whitespace=True)


class CandidateApplicationSerializer(serializers.ModelSerializer):
    student_email = serializers.EmailField(source="student.email", read_only=True)
    student_name = serializers.SerializerMethodField()
    student_number = serializers.SerializerMethodField()
    internship_offer_title = serializers.CharField(source="internship_offer.title", read_only=True)
    company_name = serializers.CharField(source="internship_offer.company.legal_name", read_only=True)
    course_id = serializers.IntegerField(source="internship_offer.course_id", read_only=True)
    course_name = serializers.CharField(source="internship_offer.course.name", read_only=True)
    school_year_code = serializers.CharField(source="school_year.code", read_only=True)
    assignment_id = serializers.UUIDField(read_only=True, allow_null=True)
    assignment_status = serializers.CharField(read_only=True, allow_null=True)

    class Meta:
        model = CandidateApplication
        fields = [
            "id",
            "student",
            "student_email",
            "student_name",
            "student_number",
            "internship_offer",
            "internship_offer_title",
            "company_name",
            "course_id",
            "course_name",
            "school_year",
            "school_year_code",
            "status",
            "assignment_id",
            "assignment_status",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "enrollment",
            "student",
            "academic_year",
            "status",
            "proposed_by",
            "proposed_at",
            "responded_at",
            "archived_at",
            "retention_expires_at",
        ]

    def get_student_name(self, obj):
        details = getattr(getattr(obj.student, "student_profile", None), "details", None)
        if details and getattr(details, "full_name", ""):
            return _clean_student_name(obj.student, details.full_name, details)
        name = (obj.student.get_full_name() or "").strip()
        return _clean_student_name(obj.student, name) or obj.student.email or ""

    def get_student_number(self, obj):
        details = getattr(getattr(obj.student, "student_profile", None), "details", None)
        if details and getattr(details, "student_number", ""):
            return details.student_number
        profile = getattr(obj.student, "student_profile", None)
        return getattr(profile, "student_number", "") or ""


class CandidateApplicationCreateSerializer(serializers.Serializer):
    internship_offer = serializers.PrimaryKeyRelatedField(
        queryset=Internship.objects.select_related("course", "company"),
    )


class CandidateApplicationStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=[
            (CandidateApplication.STATUS_SHORTLISTED, CandidateApplication.STATUS_SHORTLISTED),
            (CandidateApplication.STATUS_REJECTED, CandidateApplication.STATUS_REJECTED),
            (CandidateApplication.STATUS_WITHDRAWN, CandidateApplication.STATUS_WITHDRAWN),
        ]
    )


class _AssignmentTutorLocationMixin(serializers.Serializer):
    """Phase 3 read fields for ``company_tutor`` and ``company_location``.

    Reusable by every assignment serializer so the API surface is uniform.
    All fields are read-only here; mutation goes through the explicit
    ``assign_tutor`` / ``assign_location`` / ``remove_*`` actions on
    ``CompanyInternshipViewSet``.
    """

    company_tutor = serializers.PrimaryKeyRelatedField(read_only=True)
    company_tutor_id = serializers.IntegerField(source="company_tutor.id", read_only=True, default=None)
    company_tutor_name = serializers.SerializerMethodField()
    company_tutor_email = serializers.EmailField(source="company_tutor.email", read_only=True, default="")
    company_tutor_phone = serializers.SerializerMethodField()
    company_tutor_position = serializers.SerializerMethodField()
    company_location = serializers.PrimaryKeyRelatedField(read_only=True)
    company_location_id = serializers.IntegerField(source="company_location.id", read_only=True, default=None)
    company_location_name = serializers.SerializerMethodField()

    def get_company_tutor_name(self, obj):
        tutor = getattr(obj, "company_tutor", None)
        if not tutor:
            return ""
        full = (tutor.get_full_name() or "").strip()
        return full or (tutor.email or "")

    def _company_tutor_profile(self, obj):
        tutor = getattr(obj, "company_tutor", None)
        if not tutor:
            return None
        try:
            return tutor.company_tutor
        except CompanyTutor.DoesNotExist:
            return None

    def get_company_tutor_phone(self, obj):
        profile = self._company_tutor_profile(obj)
        return getattr(profile, "phone", "") or ""

    def get_company_tutor_position(self, obj):
        profile = self._company_tutor_profile(obj)
        return getattr(profile, "position", "") or ""

    def get_company_location_name(self, obj):
        location = getattr(obj, "company_location", None)
        if location is not None:
            return getattr(location, "name", "") or ""
        company = getattr(getattr(obj, "internship", None), "company", None)
        label = (
            getattr(company, "trade_name", "")
            or getattr(company, "legal_name", "")
            or getattr(company, "name", "")
            or "Empresa"
        )
        return f"{label} (empresa mãe)"


_TUTOR_LOCATION_FIELDS = (
    "company_tutor",
    "company_tutor_id",
    "company_tutor_name",
    "company_tutor_email",
    "company_tutor_phone",
    "company_tutor_position",
    "company_location",
    "company_location_id",
    "company_location_name",
    "assignment_operational_state",
)


class AssignmentOperationalResponsibilityHistorySerializer(serializers.ModelSerializer):
    previous_company_tutor_name = serializers.SerializerMethodField()
    previous_company_tutor_email = serializers.EmailField(source="previous_company_tutor.email", read_only=True, default="")
    new_company_tutor_name = serializers.SerializerMethodField()
    new_company_tutor_email = serializers.EmailField(source="new_company_tutor.email", read_only=True, default="")
    changed_by_name = serializers.SerializerMethodField()
    changed_by_email = serializers.EmailField(source="changed_by.email", read_only=True, default="")

    class Meta:
        model = AssignmentOperationalResponsibilityHistory
        fields = [
            "id",
            "previous_company_tutor",
            "previous_company_tutor_name",
            "previous_company_tutor_email",
            "new_company_tutor",
            "new_company_tutor_name",
            "new_company_tutor_email",
            "previous_actor_role",
            "new_actor_role",
            "changed_by",
            "changed_by_name",
            "changed_by_email",
            "reason",
            "note",
            "effective_at",
            "created_at",
        ]
        read_only_fields = fields

    def _user_label(self, user):
        if not user:
            return ""
        full = (user.get_full_name() or "").strip()
        return full or (user.email or "")

    def get_previous_company_tutor_name(self, obj):
        return self._user_label(getattr(obj, "previous_company_tutor", None))

    def get_new_company_tutor_name(self, obj):
        return self._user_label(getattr(obj, "new_company_tutor", None))

    def get_changed_by_name(self, obj):
        return self._user_label(getattr(obj, "changed_by", None))


class InternshipFollowUpRecordSerializer(serializers.ModelSerializer):
    assignment = serializers.PrimaryKeyRelatedField(read_only=True)
    created_by = serializers.PrimaryKeyRelatedField(read_only=True)
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = InternshipFollowUpRecord
        fields = [
            "id",
            "assignment",
            "created_by",
            "created_by_name",
            "contact_date",
            "contact_type",
            "participants",
            "participant_notes",
            "summary",
            "internal_notes",
            "next_steps",
            "requires_follow_up",
            "follow_up_due_date",
            "visibility",
            "archived_at",
            "archived_by",
            "archive_reason",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "assignment",
            "created_by",
            "created_by_name",
            "archived_at",
            "archived_by",
            "archive_reason",
            "created_at",
            "updated_at",
        ]

    def get_created_by_name(self, obj):
        user = getattr(obj, "created_by", None)
        if not user:
            return ""
        full = (user.get_full_name() or "").strip()
        return full or getattr(user, "email", "") or getattr(user, "username", "")

    def validate(self, attrs):
        attrs = super().validate(attrs)
        requires_follow_up = attrs.get(
            "requires_follow_up",
            getattr(self.instance, "requires_follow_up", False),
        )
        follow_up_due_date = attrs.get(
            "follow_up_due_date",
            getattr(self.instance, "follow_up_due_date", None),
        )
        if requires_follow_up and not follow_up_due_date:
            raise serializers.ValidationError(
                {"follow_up_due_date": "A data prevista é obrigatória quando requer novo contacto."}
            )
        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get("request")
        user = getattr(request, "user", None) if request else None
        acting_context = get_request_acting_context(request, user) if request and user else None
        school_contexts = {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}
        if not (getattr(user, "is_staff", False) or acting_context in school_contexts):
            data["internal_notes"] = ""
            data.pop("archived_at", None)
            data.pop("archived_by", None)
            data.pop("archive_reason", None)
        return data


class AssignmentSerializer(_AssignmentTutorLocationMixin, serializers.ModelSerializer):
    proposed_by = serializers.PrimaryKeyRelatedField(read_only=True)
    internship = InternshipSerializer(read_only=True)
    student = serializers.SerializerMethodField()
    academic_year = serializers.SerializerMethodField()
    student_label = serializers.SerializerMethodField()
    student_full_name = serializers.SerializerMethodField()
    student_email = serializers.SerializerMethodField()
    student_number = serializers.SerializerMethodField()
    course_id = serializers.SerializerMethodField()
    course_name = serializers.SerializerMethodField()
    company_id = serializers.SerializerMethodField()
    company_name = serializers.SerializerMethodField()
    company_uses_tutors = serializers.SerializerMethodField()
    approved_minutes = serializers.SerializerMethodField()
    required_minutes = serializers.SerializerMethodField()
    missing_expected_days_count = serializers.SerializerMethodField()
    completion_ready = serializers.SerializerMethodField()

    class Meta:
        model = InternshipAssignment
        fields = [
            "id",
            "internship",
            "enrollment",
            "student",
            "academic_year",
            "status",
            "proposed_by",
            "proposed_at",
            "responded_at",
            "note",
            "interruption_requested_at",
            "interruption_requested_by",
            "interruption_reason",
            "interruption_decided_at",
            "interruption_decided_by",
            "interruption_decision_note",
            "closed_early_at",
            "closed_early_reason",
            "archived_at",
            "retention_expires_at",
            "student_label",
            "student_full_name",
            "student_email",
            "student_number",
            "course_id",
            "course_name",
            "company_id",
            "company_name",
            "company_uses_tutors",
            "approved_minutes",
            "required_minutes",
            "missing_expected_days_count",
            "completion_ready",
            "company_classification",
            "company_evaluation_comment",
            "company_completion_confirmed",
            "company_evaluated_at",
            *_TUTOR_LOCATION_FIELDS,
        ]
        read_only_fields = fields

    def _student_user(self, obj):
        profile = getattr(obj, "enrollment", None)
        profile = getattr(profile, "student_profile", None)
        return getattr(profile, "user", None)

    def _details(self, obj):
        profile = getattr(getattr(obj, "enrollment", None), "student_profile", None)
        return getattr(profile, "details", None)

    def get_student_full_name(self, obj):
        student = self._student_user(obj)
        if not student:
            return ""
        details = self._details(obj)
        if details and details.full_name:
            return _clean_student_name(student, details.full_name, details)
        name = (student.get_full_name() or "").strip()
        return _clean_student_name(student, name, details) or student.username or student.email or ""

    def get_student_email(self, obj):
        student = self._student_user(obj)
        return student.email if student else ""

    def get_student_number(self, obj):
        details = self._details(obj)
        if details and getattr(details, "student_number", ""):
            return details.student_number
        profile = getattr(getattr(obj, "enrollment", None), "student_profile", None)
        return getattr(profile, "student_number", "") or ""

    def get_student_label(self, obj):
        name = self.get_student_full_name(obj)
        email = self.get_student_email(obj)
        if name and email:
            return f"{name} — {email}"
        return email or name or "Aluno"

    def get_student(self, obj):
        student = self._student_user(obj)
        return student.id if student else None

    def get_academic_year(self, obj):
        school_year = getattr(getattr(obj, "enrollment", None), "school_year", None)
        return getattr(school_year, "code", "") or ""

    def get_course_id(self, obj):
        internship = getattr(obj, "internship", None)
        return getattr(internship, "course_id", None)

    def get_course_name(self, obj):
        course = getattr(getattr(obj, "internship", None), "course", None)
        return getattr(course, "name", "") if course else ""

    def get_company_id(self, obj):
        internship = getattr(obj, "internship", None)
        company = getattr(internship, "company", None)
        return str(getattr(company, "uuid", "")) if company else ""

    def get_company_name(self, obj):
        company = getattr(getattr(obj, "internship", None), "company", None)
        return getattr(company, "legal_name", "") or getattr(company, "trade_name", "") if company else ""

    def get_company_uses_tutors(self, obj):
        company = getattr(getattr(obj, "internship", None), "company", None)
        return bool(getattr(company, "uses_tutors", False))

    def _required_minutes(self, obj):
        return assignment_required_minutes(obj)

    def _approved_minutes(self, obj):
        return assignment_progress_snapshot(obj)["approved_minutes"]

    def get_required_minutes(self, obj):
        return self._required_minutes(obj)

    def get_approved_minutes(self, obj):
        return self._approved_minutes(obj)

    def get_missing_expected_days_count(self, obj):
        return count_missing_expected_days(obj)

    def get_completion_ready(self, obj):
        return bool(build_assignment_completion_checklist(obj)["can_complete_now"])


class InternshipFinalizeSerializer(serializers.Serializer):
    explicit_edit = serializers.BooleanField(required=False, default=False, write_only=True)
    reason = serializers.CharField(required=False, allow_blank=True, trim_whitespace=True, write_only=True)
    retroactive_correction = serializers.BooleanField(required=False, default=False, write_only=True)
    retroactive_regularization_until = serializers.DateField(required=False, allow_null=True, write_only=True)
    planned_start_date = serializers.DateField(required=False, allow_null=True)
    required_total_minutes = serializers.IntegerField(required=False, min_value=1)
    start_date = serializers.DateField(required=False, allow_null=True)
    end_date = serializers.DateField(required=False, allow_null=True)
    final_start_date = serializers.DateField(required=False, allow_null=True)
    final_end_date = serializers.DateField(required=False, allow_null=True)
    final_weekdays = serializers.ListField(child=serializers.CharField(), required=False)
    final_days = InternshipScheduleDaySerializer(many=True, required=False)
    final_time_start = serializers.TimeField(required=False, allow_null=True)
    final_time_end = serializers.TimeField(required=False, allow_null=True)
    final_break_minutes = serializers.IntegerField(required=False, min_value=0)
    final_total_minutes = serializers.IntegerField(required=False, min_value=1)

    def validate(self, attrs):
        internship = self.context.get("internship")
        start = attrs.get("start_date")
        end = attrs.get("end_date")
        if start and end and start > end:
            raise serializers.ValidationError({"end_date": "Fim deve ser depois do inicio."})
        start = attrs.get("final_time_start")
        end = attrs.get("final_time_end")
        if start and end and start >= end:
            raise serializers.ValidationError({"final_time_end": "End time must be after start time."})
        window_minutes = compute_daily_minutes(
            time_start=start,
            time_end=end,
            break_minutes=attrs.get("final_break_minutes"),
        )
        if start and end and window_minutes is not None and window_minutes <= 0:
            raise serializers.ValidationError(
                {"final_break_minutes": "A pausa deve ser inferior ao período diário de trabalho."}
            )
        final_days = attrs.get("final_days")
        if final_days:
            normalized_days = normalize_schedule_day_payload(final_days)
            attrs["final_days"] = normalized_days
            attrs["final_weekdays"] = [item["weekday"] for item in normalized_days if item["is_active"]]
        elif "final_weekdays" in attrs:
            attrs["final_weekdays"] = normalize_weekday_list(attrs.get("final_weekdays") or [])
        if ("final_days" in attrs or "final_weekdays" in attrs) and not (attrs.get("final_weekdays") or []):
            raise serializers.ValidationError({"final_days": "Selecione pelo menos um dia."})
        if window_minutes is not None:
            attrs["final_total_minutes"] = window_minutes
        retroactive_correction = bool(attrs.get("retroactive_correction"))
        planned_start_date = attrs.get("planned_start_date")
        # The standard forward-planning flow forbids past start dates. A
        # deliberate retroactive correction (director/super director) is the
        # only way to set a start date in the past, and is validated below.
        if (
            not retroactive_correction
            and planned_start_date
            and planned_start_date < timezone.localdate()
        ):
            raise serializers.ValidationError(
                {"planned_start_date": "A data de início planeada não pode ser anterior à data atual."}
            )
        if planned_start_date and not attrs.get("final_start_date"):
            attrs["final_start_date"] = planned_start_date
        derived_end_date = compute_projected_end_date(
            start_date=attrs.get("final_start_date") or attrs.get("planned_start_date"),
            weekdays=attrs.get("final_weekdays"),
            required_total_minutes=attrs.get("required_total_minutes"),
            daily_minutes=attrs.get("final_total_minutes"),
        )
        if derived_end_date is not None and not attrs.get("final_end_date"):
            attrs["final_end_date"] = derived_end_date
        if retroactive_correction:
            today = timezone.localdate()
            final_start_date = attrs.get("final_start_date")
            if not final_start_date:
                raise serializers.ValidationError(
                    {"final_start_date": "Indique a data real de início para a correção retroativa."}
                )
            if final_start_date >= today:
                raise serializers.ValidationError(
                    {"final_start_date": "A correção retroativa exige uma data anterior à data atual."}
                )
            if not (attrs.get("reason") or "").strip():
                raise serializers.ValidationError(
                    {"reason": "A justificação é obrigatória para a correção retroativa."}
                )
            until = attrs.get("retroactive_regularization_until")
            if until is None:
                raise serializers.ValidationError(
                    {
                        "retroactive_regularization_until": "Indique a data limite de regularização dos sumários retroativos."
                    }
                )
            if until < today:
                raise serializers.ValidationError(
                    {
                        "retroactive_regularization_until": "A data limite de regularização não pode ser anterior à data atual."
                    }
                )
            school_year = getattr(internship, "school_year", None) if internship is not None else None
            if school_year is not None and (
                final_start_date < school_year.starts_on or final_start_date > school_year.ends_on
            ):
                raise serializers.ValidationError(
                    {"final_start_date": "A data de início tem de pertencer ao ano letivo do estágio."}
                )
        if internship is not None:
            final_state = get_final_planning_state(internship=internship, overrides=attrs)
            if not final_state["is_complete"]:
                raise serializers.ValidationError(
                    {
                        "detail": "Falta fechar o planeamento final antes de iniciar a fase operacional do diário.",
                        "final_planning": final_state["reasons"],
                    }
                )
        return attrs


class CompanyInternshipListSerializer(_AssignmentTutorLocationMixin, serializers.ModelSerializer):
    student_name = serializers.SerializerMethodField()
    student_email = serializers.SerializerMethodField()
    student_number = serializers.SerializerMethodField()
    course_name = serializers.CharField(source="internship.course.name", read_only=True)
    class_group = serializers.CharField(source="enrollment.class_group", read_only=True)
    curricular_year = serializers.IntegerField(source="enrollment.curricular_year", read_only=True)
    school_year = serializers.CharField(source="enrollment.school_year.code", read_only=True)
    internship_id = serializers.UUIDField(source="internship.id", read_only=True)
    internship_title = serializers.CharField(source="internship.title", read_only=True)
    internship_status = serializers.CharField(source="internship.status", read_only=True)
    internship_start_date = serializers.DateField(source="internship.start_date", read_only=True)
    internship_end_date = serializers.DateField(source="internship.end_date", read_only=True)
    daily_summary_report = serializers.SerializerMethodField()

    class Meta:
        model = InternshipAssignment
        fields = [
            "id",
            "student_name",
            "student_email",
            "student_number",
            "course_name",
            "class_group",
            "curricular_year",
            "school_year",
            "status",
            "interruption_requested_at",
            "interruption_reason",
            "interruption_decided_at",
            "interruption_decision_note",
            "internship_id",
            "internship_title",
            "internship_status",
            "internship_start_date",
            "internship_end_date",
            "daily_summary_report",
            "company_classification",
            "company_completion_confirmed",
            "company_evaluated_at",
            *_TUTOR_LOCATION_FIELDS,
        ]
        read_only_fields = fields

    def _student_profile(self, obj):
        return getattr(getattr(obj, "enrollment", None), "student_profile", None)

    def _student_user(self, obj):
        return getattr(self._student_profile(obj), "user", None)

    def get_student_name(self, obj):
        profile = self._student_profile(obj)
        details = getattr(profile, "details", None)
        student = self._student_user(obj)
        if details and getattr(details, "full_name", ""):
            return _clean_student_name(student, details.full_name, details)
        if not student:
            return ""
        name = (student.get_full_name() or "").strip()
        return _clean_student_name(student, name, details) or student.email or ""

    def get_student_email(self, obj):
        student = self._student_user(obj)
        return getattr(student, "email", "") if student else ""

    def get_student_number(self, obj):
        profile = self._student_profile(obj)
        details = getattr(profile, "details", None)
        if details and getattr(details, "student_number", ""):
            return details.student_number
        return getattr(profile, "student_number", "") or ""

    def get_daily_summary_report(self, obj):
        try:
            report = obj.daily_summary_report
        except InternshipDailySummaryReport.DoesNotExist:
            report = None
        if not report or report.status != InternshipDailySummaryReport.STATUS_APPROVED:
            return None
        return CompanyDailySummaryReportSerializer(report, context=self.context).data


class CompanyTimesheetEntrySerializer(serializers.ModelSerializer):
    academic_year = serializers.SerializerMethodField()

    class Meta:
        model = TimesheetEntry
        fields = [
            "id",
            "date",
            "start_time",
            "end_time",
            "break_minutes",
            "total_minutes",
            "notes",
            "status",
            "submitted_at",
            "approved_at",
            "rejection_reason",
            "academic_year",
        ]
        read_only_fields = fields

    def get_academic_year(self, obj):
        return obj.academic_year or ""


class CompanyDailyLogEntryReadSerializer(serializers.ModelSerializer):
    evidence_count = serializers.IntegerField(read_only=True)
    reviewed_by = serializers.SerializerMethodField()
    reviewed_by_role = serializers.SerializerMethodField()
    validation_type = serializers.SerializerMethodField()
    has_director_feedback = serializers.SerializerMethodField()
    attendance_confirmed_by = serializers.SerializerMethodField()

    class Meta:
        model = InternshipDailyLogEntry
        fields = [
            "id",
            "entry_date",
            "hours",
            "source_type",
            "extraordinary_reason",
            "status",
            "activities_summary",
            "observations_by_student",
            "director_feedback",
            "has_director_feedback",
            "attendance_status",
            "attendance_confirmed_at",
            "attendance_confirmed_by",
            "attendance_note",
            "submitted_at",
            "reviewed_at",
            "reviewed_by",
            "reviewed_by_role",
            "validation_type",
            "updated_at",
            "evidence_count",
        ]
        read_only_fields = fields

    def get_attendance_confirmed_by(self, obj):
        return _validation_actor_payload(getattr(obj, "attendance_confirmed_by", None))

    def get_reviewed_by(self, obj):
        return _validation_actor_payload(getattr(obj, "reviewed_by", None))

    def get_reviewed_by_role(self, obj):
        return _validation_actor_role(getattr(obj, "reviewed_by", None))

    def get_validation_type(self, obj):
        return "operational_daily_log_validation" if getattr(obj, "reviewed_at", None) else None

    def get_has_director_feedback(self, obj):
        return bool((obj.director_feedback or "").strip())


class BaseFinalEvaluationSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = InternshipFinalEvaluation
        fields = [
            "status",
            "final_grade",
            "company_submitted_at",
            "finalized_at",
        ]
        read_only_fields = fields


class CompanyFinalEvaluationSummarySerializer(BaseFinalEvaluationSummarySerializer):
    pass


class DirectorFinalEvaluationSummarySerializer(BaseFinalEvaluationSummarySerializer):
    class Meta(BaseFinalEvaluationSummarySerializer.Meta):
        fields = BaseFinalEvaluationSummarySerializer.Meta.fields + [
            "reviewed_at",
        ]
        read_only_fields = fields


class CompanyInternshipDetailSerializer(_AssignmentTutorLocationMixin, serializers.ModelSerializer):
    internship = InternshipSerializer(read_only=True)
    student_profile = serializers.SerializerMethodField()
    school_year = serializers.CharField(source="enrollment.school_year.code", read_only=True)
    assignment_status = serializers.CharField(source="status", read_only=True)
    planning_summary = serializers.SerializerMethodField()
    daily_log_summary = serializers.SerializerMethodField()
    expected_days = serializers.SerializerMethodField()
    daily_log_entries = serializers.SerializerMethodField()
    timesheet_summary = serializers.SerializerMethodField()
    timesheet_entries = serializers.SerializerMethodField()
    daily_summary_report = serializers.SerializerMethodField()
    final_evaluation_summary = serializers.SerializerMethodField()
    operational_responsibility_history = serializers.SerializerMethodField()
    permissions = serializers.SerializerMethodField()

    class Meta:
        model = InternshipAssignment
        fields = [
            "id",
            "assignment_status",
            "school_year",
            "proposed_at",
            "responded_at",
            "interruption_requested_at",
            "interruption_requested_by",
            "interruption_reason",
            "interruption_decided_at",
            "interruption_decided_by",
            "interruption_decision_note",
            "internship",
            "student_profile",
            "planning_summary",
            "daily_log_summary",
            "expected_days",
            "daily_log_entries",
            "daily_summary_report",
            "timesheet_summary",
            "timesheet_entries",
            "company_classification",
            "company_evaluation_comment",
            "company_completion_confirmed",
            "company_evaluated_at",
            "final_evaluation_summary",
            "operational_responsibility_history",
            "permissions",
            *_TUTOR_LOCATION_FIELDS,
        ]
        read_only_fields = fields

    def _timesheet_queryset(self, obj):
        # Legacy-only reporting surface for company detail views. Mainline
        # internship tracking now uses the daily-log domain.
        student = getattr(getattr(obj, "enrollment", None), "student_profile", None)
        student = getattr(student, "user", None)
        school_year = getattr(getattr(obj, "enrollment", None), "school_year", None)
        qs = TimesheetEntry.objects.filter(
            internship=obj.internship,
            student=student,
        ).order_by("-date", "-start_time")
        if school_year:
            qs = qs.filter(academic_year=school_year.code)
        return qs

    def _daily_log(self, obj):
        try:
            return obj.daily_log
        except InternshipDailyLog.DoesNotExist:
            return None

    def get_student_profile(self, obj):
        enrollment = getattr(obj, "enrollment", None)
        profile = getattr(enrollment, "student_profile", None)
        student = getattr(profile, "user", None)
        details = getattr(profile, "details", None)
        full_name = ""
        student_number = getattr(profile, "student_number", "") or ""
        if details and getattr(details, "full_name", ""):
            full_name = _clean_student_name(student, details.full_name, details)
        elif student:
            full_name = _clean_student_name(student, (student.get_full_name() or "").strip(), details)
        if details and getattr(details, "student_number", ""):
            student_number = details.student_number
        return {
            "id": getattr(student, "id", None),
            "full_name": full_name or getattr(student, "email", "") or "",
            "email": getattr(student, "email", "") if student else "",
            "student_number": student_number,
            "class_group": getattr(enrollment, "class_group", "") or "",
            "curricular_year": getattr(enrollment, "curricular_year", None),
        }

    def get_planning_summary(self, obj):
        internship = obj.internship
        expected_days_count = getattr(obj, "expected_log_days", None)
        if expected_days_count is not None:
            expected_days_count = obj.expected_log_days.count()
        else:
            expected_days_count = 0
        return {
            "title": internship.title,
            "role": internship.title,
            "start_date": internship.final_start_date or internship.start_date,
            "end_date": internship.final_end_date or internship.end_date,
            "final_time_start": internship.final_time_start,
            "final_time_end": internship.final_time_end,
            "final_break_minutes": internship.final_break_minutes,
            "final_total_minutes": internship.final_total_minutes,
            "required_total_minutes": internship.required_total_minutes,
            "required_total_hours": round(int(internship.required_total_minutes or 0) / 60, 2)
            if internship.required_total_minutes else 0,
            "final_days": InternshipSerializer(internship, context=self.context).data.get("final_days", []),
            "planning_readiness": get_internship_planning_readiness(internship=internship),
            "expected_days_count": expected_days_count,
        }

    def get_daily_log_summary(self, obj):
        daily_log = self._daily_log(obj)
        if not daily_log:
            return {
                "status": "",
                "total_required_hours": 0,
                "approved_hours": 0,
                "submitted_hours": 0,
                "pending_hours": 0,
                "remaining_hours": 0,
                "execution_percentage": 0,
                "expected_days_count": 0,
                "submitted_expected_days_count": 0,
                "approved_expected_days_count": 0,
                "missing_expected_days_count": 0,
            }
        total_required = int(daily_log.total_required_hours or 0)
        approved = int(daily_log.approved_hours or 0)
        submitted = int(daily_log.submitted_hours or 0)

        return {
            "status": daily_log.status,
            "total_required_hours": total_required,
            "approved_hours": approved,
            "submitted_hours": submitted,
            "pending_hours": max(0, submitted - approved),
            "remaining_hours": daily_log.get_remaining_hours(),
            "execution_percentage": round((approved / total_required) * 100, 1) if total_required > 0 else 0,
            "expected_days_count": daily_log.assignment.expected_log_days.count(),
            "submitted_expected_days_count": count_submitted_expected_days(daily_log.assignment),
            "approved_expected_days_count": count_approved_expected_days(daily_log.assignment),
            "missing_expected_days_count": count_missing_expected_days(daily_log.assignment),
        }

    def get_daily_log_entries(self, obj):
        daily_log = self._daily_log(obj)
        if not daily_log:
            return []
        entries = daily_log.entries.annotate(
            evidence_count=models.Count("evidence_files", distinct=True)
        ).order_by("-entry_date", "-updated_at")
        return CompanyDailyLogEntryReadSerializer(entries, many=True, context=self.context).data

    def get_expected_days(self, obj):
        rows = getattr(obj, "_prefetched_objects_cache", {}).get("expected_log_days")
        if rows is None:
            rows = expected_day_summary_queryset(obj.expected_log_days.all())
        return CompanyExpectedDaySummarySerializer(rows, many=True, context=self.context).data

    def get_timesheet_summary(self, obj):
        qs = self._timesheet_queryset(obj)
        approved_minutes = qs.filter(status=TimesheetEntry.STATUS_APPROVED).aggregate(
            total=models.Sum("total_minutes")
        ).get("total") or 0
        total_minutes = qs.aggregate(total=models.Sum("total_minutes")).get("total") or 0
        return {
            "entries_count": qs.count(),
            "approved_entries_count": qs.filter(status=TimesheetEntry.STATUS_APPROVED).count(),
            "total_minutes": int(total_minutes),
            "approved_minutes": int(approved_minutes),
            "total_hours": round(int(total_minutes) / 60, 2),
            "approved_hours": round(int(approved_minutes) / 60, 2),
        }

    def get_timesheet_entries(self, obj):
        qs = self._timesheet_queryset(obj)
        return CompanyTimesheetEntrySerializer(qs, many=True).data

    def get_daily_summary_report(self, obj):
        try:
            report = obj.daily_summary_report
        except InternshipDailySummaryReport.DoesNotExist:
            report = None
        if not report or report.status != InternshipDailySummaryReport.STATUS_APPROVED:
            return None
        return CompanyDailySummaryReportSerializer(report, context=self.context).data

    def get_final_evaluation_summary(self, obj):
        try:
            evaluation = obj.final_evaluation
        except InternshipFinalEvaluation.DoesNotExist:
            evaluation = None
        if evaluation is None:
            return None
        return CompanyFinalEvaluationSummarySerializer(evaluation, context=self.context).data

    def get_operational_responsibility_history(self, obj):
        queryset = obj.operational_responsibility_history.select_related(
            "previous_company_tutor",
            "new_company_tutor",
            "changed_by",
        ).all()
        return AssignmentOperationalResponsibilityHistorySerializer(queryset, many=True, context=self.context).data

    def get_permissions(self, obj):
        from internships.permissions import (
            assignment_has_operational_tutor,
            assignment_operated_by_institutional_company,
        )

        has_tutor_validator = assignment_has_operational_tutor(obj)
        company_operational = assignment_operated_by_institutional_company(obj)
        return {
            "can_view_daily_logs": True,
            # Pedagogical validation of the daily log is exclusive to the Course
            # Director (Phase 2). The institutional company only confirms
            # attendance and signals divergences/absences.
            "can_validate_daily_logs": False,
            "can_validate_attendance": company_operational,
            "can_review_daily_summary_report": False,
            "can_review_pedagogical_summary": False,
            "operational_validator_role": "company_tutor" if has_tutor_validator else "company",
        }


class CompanyAssignmentEvaluationSerializer(serializers.Serializer):
    classification = serializers.IntegerField(min_value=0, max_value=20)
    comment = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    completion_confirmation = serializers.BooleanField(required=False, default=False)


class CompanyFinalEvaluationUpsertSerializer(serializers.Serializer):
    tutor_name = serializers.CharField()
    tutor_phone = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    orientador_name = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    attendance_punctuality = serializers.IntegerField()
    interpersonal_relationship = serializers.IntegerField()
    integration_company_culture = serializers.IntegerField()
    initiative = serializers.IntegerField()
    technical_domain = serializers.IntegerField()
    rigor_quality = serializers.IntegerField()
    safety_rules = serializers.IntegerField()
    technical_competences = serializers.IntegerField()
    report = serializers.IntegerField()
    observations = serializers.CharField(required=False, allow_blank=True, allow_null=True)

    def validate(self, attrs):
        attrs["tutor_name"] = (attrs.get("tutor_name") or "").strip()
        attrs["tutor_phone"] = (attrs.get("tutor_phone") or "").strip()
        attrs["orientador_name"] = (attrs.get("orientador_name") or "").strip()
        attrs["observations"] = (attrs.get("observations") or "").strip()
        if not attrs["tutor_name"]:
            raise serializers.ValidationError({"tutor_name": "This field may not be blank."})
        return attrs


class CompanyFinalEvaluationSerializer(serializers.ModelSerializer):
    assignment = serializers.UUIDField(source="assignment_id", read_only=True)

    class Meta:
        model = InternshipFinalEvaluation
        fields = [
            "id",
            "assignment",
            "status",
            "tutor_name",
            "tutor_phone",
            "orientador_name",
            "attendance_punctuality",
            "interpersonal_relationship",
            "integration_company_culture",
            "initiative",
            "technical_domain",
            "rigor_quality",
            "safety_rules",
            "technical_competences",
            "report",
            "observations",
            "attitudes_weight_used",
            "knowledge_capabilities_weight_used",
            "attitudes_average",
            "knowledge_capabilities_average",
            "final_grade",
            "company_submitted_at",
            "reviewed_at",
            "finalized_at",
        ]
        read_only_fields = fields


class StudentFinalEvaluationSerializer(CompanyFinalEvaluationSerializer):
    pdf_url = serializers.SerializerMethodField()
    reviewed_by = serializers.SerializerMethodField()
    company = serializers.SerializerMethodField()
    course = serializers.SerializerMethodField()

    class Meta(CompanyFinalEvaluationSerializer.Meta):
        fields = CompanyFinalEvaluationSerializer.Meta.fields + [
            "pdf_url",
            "reviewed_by",
            "company",
            "course",
        ]
        read_only_fields = fields

    def get_pdf_url(self, obj):
        request = self.context.get("request")
        url = f"/api/assignments/{obj.assignment_id}/final-evaluation.pdf"
        if request:
            return request.build_absolute_uri(url)
        return url

    def get_reviewed_by(self, obj):
        user = getattr(obj, "reviewed_by", None)
        if not user:
            return None
        return {
            "id": user.id,
            "full_name": (user.get_full_name() or "").strip() or user.email or "Direção de Curso",
        }

    def get_company(self, obj):
        company = getattr(getattr(obj.assignment, "internship", None), "company", None)
        return (
            getattr(company, "trade_name", "")
            or getattr(company, "legal_name", "")
            or getattr(company, "nome_empresa", "")
            or ""
        )

    def get_course(self, obj):
        course = getattr(getattr(obj.assignment, "enrollment", None), "course", None)
        course = course or getattr(getattr(obj.assignment, "internship", None), "course", None)
        if not course:
            return ""
        return getattr(course, "name", "") or getattr(course, "code", "") or ""


class CompanyFinalEvaluationSubmitSerializer(serializers.Serializer):
    pass


class DirectorFinalEvaluationValidateSerializer(serializers.Serializer):
    pass


class FinalEvaluationPolicySerializer(serializers.ModelSerializer):
    school_year_code = serializers.CharField(source="school_year.code", read_only=True)
    course_name = serializers.CharField(source="course.name", read_only=True)
    course_code = serializers.CharField(source="course.code", read_only=True)

    class Meta:
        model = FinalEvaluationPolicy
        fields = [
            "id",
            "school_year",
            "school_year_code",
            "course",
            "course_name",
            "course_code",
            "attitudes_weight",
            "knowledge_capabilities_weight",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class FinalEvaluationPolicyWriteSerializer(serializers.Serializer):
    attitudes_weight = serializers.DecimalField(max_digits=5, decimal_places=4)
    knowledge_capabilities_weight = serializers.DecimalField(max_digits=5, decimal_places=4)


# Upload validation moved to core.security.uploads. The symbols above
# (MAX_UPLOAD_FILE_SIZE, *_SIGNATURE, validate_document_upload, ...) are
# re-exported from the import block at the top of this file for callers that
# still import them from here.


class AbsoluteFileField(serializers.FileField):
    def to_representation(self, value):
        if not value:
            return ""
        try:
            url = value.url
        except ValueError:
            return ""
        request = self.context.get("request")
        return request.build_absolute_uri(url) if request else url


class DocumentTemplateSerializer(serializers.ModelSerializer):
    file = AbsoluteFileField()

    class Meta:
        model = DocumentTemplate
        fields = [
            "id",
            "code",
            "name",
            "description",
            "file",
            "course",
            "school_year",
            "is_active",
            "is_required",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]

    def validate_file(self, value):
        return validate_document_upload(value)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if self.instance is None and attrs.get("file") in (None, ""):
            raise serializers.ValidationError({"file": "This field is required."})
        if self.instance is None and not (attrs.get("code") or "").strip():
            raise serializers.ValidationError({"code": "This field is required."})
        return attrs


class AssignmentDocumentListSerializer(serializers.ModelSerializer):
    file = AbsoluteFileField(read_only=True)
    template_code = serializers.CharField(source="template.code", read_only=True)
    template_name = serializers.CharField(source="template.name", read_only=True)
    uploaded_by = serializers.SerializerMethodField()

    class Meta:
        model = AssignmentDocument
        fields = [
            "id",
            "name",
            "file",
            "template",
            "template_code",
            "template_name",
            "status",
            "uploaded_at",
            "reviewed_at",
            "review_comment",
            "created_at",
            "updated_at",
            "uploaded_by",
        ]

    def get_uploaded_by(self, obj):
        user = getattr(obj, "uploaded_by", None)
        if user is None:
            return ""
        full_name = (user.get_full_name() or "").strip()
        return full_name or getattr(user, "email", "") or getattr(user, "username", "")


class AssignmentDocumentCreateSerializer(serializers.ModelSerializer):
    template = serializers.PrimaryKeyRelatedField(
        queryset=DocumentTemplate.objects.all(),
        required=False,
        allow_null=True,
    )

    class Meta:
        model = AssignmentDocument
        fields = ["name", "file", "template"]

    def validate_file(self, value):
        return validate_document_upload(value)

    def create(self, validated_data):
        assignment = self.context["assignment"]
        user = self.context["request"].user
        return AssignmentDocument.objects.create(
            assignment=assignment,
            uploaded_by=user,
            **validated_data,
        )


class AssignmentDocumentPatchSerializer(serializers.ModelSerializer):
    template = serializers.PrimaryKeyRelatedField(
        queryset=DocumentTemplate.objects.all(),
        required=False,
        allow_null=True,
    )
    status = serializers.ChoiceField(choices=AssignmentDocument.Status.choices, required=False)

    class Meta:
        model = AssignmentDocument
        fields = ["name", "template", "status", "review_comment"]

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if "review_comment" in attrs:
            attrs["review_comment"] = (attrs.get("review_comment") or "").strip()
        return attrs


class CompanyAssignmentInterruptionRequestSerializer(serializers.Serializer):
    reason = serializers.CharField(required=True, allow_blank=False, trim_whitespace=True)


class TimesheetEntrySerializer(serializers.ModelSerializer):
    academic_year = serializers.SerializerMethodField()
    created_by_email = serializers.SerializerMethodField()
    updated_by_email = serializers.SerializerMethodField()
    class Meta:
        model = TimesheetEntry
        fields = [
            "id",
            "internship",
            "student",
            "academic_year",
            "date",
            "start_time",
            "end_time",
            "break_minutes",
            "total_minutes",
            "notes",
            "status",
            "submitted_at",
            "approved_at",
            "approved_by",
            "rejection_reason",
            "source",
            "override_note",
            "override_at",
            "created_by",
            "updated_by",
            "created_by_email",
            "updated_by_email",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "student",
            "total_minutes",
            "status",
            "submitted_at",
            "approved_at",
            "approved_by",
            "rejection_reason",
            "source",
            "override_note",
            "override_at",
            "created_by",
            "updated_by",
            "created_by_email",
            "updated_by_email",
            "created_at",
            "updated_at",
        ]

    def validate(self, attrs):
        start = attrs.get("start_time")
        end = attrs.get("end_time")
        if start and end and start >= end:
            raise serializers.ValidationError({"end_time": "End time must be after start time."})
        academic_year = attrs.get("academic_year")
        if academic_year and not re.match(r"^\d{4}/\d{2,4}$", academic_year):
            raise serializers.ValidationError({"academic_year": "Ano letivo inválido. Ex.: 2025/2026."})
        return attrs

    def _compute_minutes(self, start, end, break_minutes):
        if not start or not end:
            return 0
        start_dt = timezone.datetime.combine(timezone.now().date(), start)
        end_dt = timezone.datetime.combine(timezone.now().date(), end)
        minutes = int((end_dt - start_dt).total_seconds() // 60)
        minutes -= int(break_minutes or 0)
        return max(minutes, 0)

    def create(self, validated_data):
        start = validated_data.get("start_time")
        end = validated_data.get("end_time")
        validated_data["total_minutes"] = self._compute_minutes(start, end, validated_data.get("break_minutes"))
        return super().create(validated_data)

    def update(self, instance, validated_data):
        start = validated_data.get("start_time", instance.start_time)
        end = validated_data.get("end_time", instance.end_time)
        break_minutes = validated_data.get("break_minutes", instance.break_minutes)
        instance.total_minutes = self._compute_minutes(start, end, break_minutes)
        return super().update(instance, validated_data)

    def get_created_by_email(self, obj):
        user = getattr(obj, "created_by", None)
        return getattr(user, "email", "") if user else ""

    def get_updated_by_email(self, obj):
        user = getattr(obj, "updated_by", None)
        return getattr(user, "email", "") if user else ""

    def get_academic_year(self, obj):
        assignment = (
            InternshipAssignment.objects.select_related("enrollment__school_year")
            .filter(
                internship=obj.internship,
                enrollment__student_profile__user=obj.student,
                status=InternshipAssignment.STATUS_ACCEPTED,
            )
            .order_by("-proposed_at")
            .first()
        )
        if assignment and assignment.enrollment_id:
            return assignment.enrollment.school_year.code
        return obj.academic_year or ""


class TimesheetOverrideSerializer(serializers.Serializer):
    date = serializers.DateField()
    start_time = serializers.TimeField()
    end_time = serializers.TimeField()
    break_minutes = serializers.IntegerField(required=False, min_value=0, default=0)
    notes = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    override_note = serializers.CharField(required=False, allow_blank=True, allow_null=True, max_length=255)
    academic_year = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    internship = serializers.UUIDField(required=False)

    def validate(self, attrs):
        start = attrs.get("start_time")
        end = attrs.get("end_time")
        if start and end and start >= end:
            raise serializers.ValidationError({"end_time": "Hora de fim deve ser depois da hora de inicio."})
        academic_year = attrs.get("academic_year")
        if academic_year and not re.match(r"^\d{4}/\d{4}$", academic_year):
            raise serializers.ValidationError({"academic_year": "Ano letivo inválido. Ex.: 2025/2026."})
        return attrs


class TimesheetSubmitSerializer(serializers.Serializer):
    pass


class TimesheetReviewSerializer(serializers.Serializer):
    rejection_reason = serializers.CharField(required=False, allow_blank=True, allow_null=True)

    def get_student_email(self, obj):
        return obj.student.email or ""

    def get_student_number(self, obj):
        details = self._details(obj)
        return getattr(details, "student_number", "") or ""

    def get_student_label(self, obj):
        name = self.get_student_full_name(obj)
        email = self.get_student_email(obj)
        if name and email:
            return f"{name} — {email}"
        return email or name or "Aluno"


class AssignmentActionSerializer(serializers.Serializer):
    note = serializers.CharField(required=False, allow_blank=True, allow_null=True)


class DailyLogEntryListSerializer(serializers.ModelSerializer):
    evidence_count = serializers.IntegerField(read_only=True)
    has_director_feedback = serializers.SerializerMethodField()

    class Meta:
        model = InternshipDailyLogEntry
        fields = [
            "id",
            "entry_date",
            "hours",
            "source_type",
            "extraordinary_reason",
            "status",
            "activities_summary",
            "updated_at",
            "submitted_at",
            "reviewed_at",
            "director_feedback",
            "observations_by_student",
            "evidence_count",
            "has_director_feedback",
        ]

    def get_has_director_feedback(self, obj):
        return bool((obj.director_feedback or "").strip())


class DailySummaryReportReviewSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=["approved", "needs_changes"])
    review_feedback = serializers.CharField(required=False, allow_blank=True, allow_null=True)

    def validate(self, attrs):
        if attrs["decision"] == "needs_changes" and not (attrs.get("review_feedback") or "").strip():
            raise serializers.ValidationError({"review_feedback": "O feedback é obrigatório quando pede alterações."})
        attrs["review_feedback"] = (attrs.get("review_feedback") or "").strip()
        return attrs


class DailySummaryReportBaseSerializer(serializers.ModelSerializer):
    pdf_url = serializers.SerializerMethodField()
    readiness = serializers.SerializerMethodField()
    snapshot = serializers.SerializerMethodField()
    submitted_by = serializers.SerializerMethodField()
    reviewed_by = serializers.SerializerMethodField()
    reviewed_by_role = serializers.SerializerMethodField()
    review_type = serializers.SerializerMethodField()

    class Meta:
        model = InternshipDailySummaryReport
        fields = [
            "id",
            "status",
            "submitted_at",
            "submitted_by",
            "reviewed_at",
            "reviewed_by",
            "reviewed_by_role",
            "review_type",
            "review_feedback",
            "generated_pdf_at",
            "pdf_url",
            "source_entry_count",
            "source_approved_hours",
            "readiness",
            "snapshot",
            "created_at",
            "updated_at",
        ]

    def _payload(self, obj):
        return get_daily_summary_report_payload(obj)

    def get_pdf_url(self, obj):
        request = self.context.get("request")
        payload = self._payload(obj)
        url = payload.get("pdf_url") or ""
        if not url:
            return ""
        if request and url.startswith("/"):
            return request.build_absolute_uri(url)
        return url

    def get_readiness(self, obj):
        return self._payload(obj)["readiness"]

    def get_snapshot(self, obj):
        return self._payload(obj)["snapshot"]

    def get_submitted_by(self, obj):
        user = getattr(obj, "submitted_by", None)
        if not user:
            return None
        return {
            "id": user.id,
            "full_name": (user.get_full_name() or "").strip() or user.email or "Utilizador",
        }

    def get_reviewed_by(self, obj):
        user = getattr(obj, "reviewed_by", None)
        if not user:
            return None
        return {
            "id": user.id,
            "full_name": (user.get_full_name() or "").strip() or user.email or "Direção de Curso",
        }

    def get_reviewed_by_role(self, obj):
        return _validation_actor_role(getattr(obj, "reviewed_by", None))

    def get_review_type(self, obj):
        return "pedagogical_summary_review" if getattr(obj, "reviewed_at", None) else None


class StudentDailySummaryReportSerializer(DailySummaryReportBaseSerializer):
    pass


class DirectorDailySummaryReportListSerializer(DailySummaryReportBaseSerializer):
    student = serializers.SerializerMethodField()
    assignment = serializers.SerializerMethodField()

    class Meta(DailySummaryReportBaseSerializer.Meta):
        fields = DailySummaryReportBaseSerializer.Meta.fields + ["student", "assignment"]

    def get_student(self, obj):
        user = obj.assignment.daily_log.student
        return {
            "id": user.id,
            "full_name": (user.get_full_name() or "").strip() or user.email or "Aluno",
            "email": user.email or "",
        }

    def get_assignment(self, obj):
        assignment = obj.assignment
        internship = assignment.internship
        return {
            "id": assignment.id,
            "internship_title": internship.title,
            "company_name": getattr(internship.company, "trade_name", "") or getattr(internship.company, "legal_name", ""),
            "course_name": getattr(internship.course, "name", ""),
            "school_year_code": getattr(assignment.enrollment.school_year, "code", ""),
        }


class CompanyDailySummaryReportSerializer(serializers.ModelSerializer):
    pdf_url = serializers.SerializerMethodField()

    class Meta:
        model = InternshipDailySummaryReport
        fields = [
            "id",
            "status",
            "submitted_at",
            "reviewed_at",
            "generated_pdf_at",
            "source_entry_count",
            "source_approved_hours",
            "pdf_url",
        ]
        read_only_fields = fields

    def get_pdf_url(self, obj):
        request = self.context.get("request")
        if not getattr(obj, "generated_pdf", None):
            return ""
        url = obj.generated_pdf.url
        return request.build_absolute_uri(url) if request else url


def expected_day_summary_queryset(queryset):
    return (
        queryset.select_related("entry", "exception")
        .annotate(
            has_exception_attachments=Exists(
                InternshipExpectedDayExceptionAttachment.objects.filter(
                    exception_id=OuterRef("exception__pk")
                )
            )
        )
        .order_by("expected_date", "id")
    )


class StudentExpectedDayExceptionSummarySerializer(serializers.ModelSerializer):
    has_attachments = serializers.BooleanField(read_only=True)
    compensation_expected_day = serializers.PrimaryKeyRelatedField(read_only=True)

    class Meta:
        model = InternshipExpectedDayException
        fields = [
            "id",
            "exception_type",
            "reason_code",
            "status",
            "student_note",
            "director_decision_note",
            "requires_compensation",
            "compensation_date",
            "compensation_expected_day",
            "submitted_at",
            "reviewed_at",
            "has_attachments",
        ]
        read_only_fields = fields


class DirectorExpectedDayExceptionSummarySerializer(StudentExpectedDayExceptionSummarySerializer):
    pass


class CompanyExpectedDayExceptionSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = InternshipExpectedDayException
        fields = [
            "id",
            "exception_type",
            "status",
            "requires_compensation",
            "compensation_date",
            "compensation_expected_day",
        ]
        read_only_fields = fields


class BaseExpectedDaySummarySerializer(serializers.ModelSerializer):
    has_entry = serializers.SerializerMethodField()
    entry_id = serializers.SerializerMethodField()
    entry_status = serializers.SerializerMethodField()
    exception = serializers.SerializerMethodField()

    class Meta:
        model = InternshipExpectedLogDay
        fields = [
            "id",
            "expected_date",
            "expected_hours",
            "status",
            "source_weekday",
            "source_type",
            "has_entry",
            "entry_id",
            "entry_status",
            "exception",
        ]
        read_only_fields = fields

    exception_serializer_class = None

    def get_has_entry(self, obj):
        return bool(getattr(obj, "entry", None))

    def get_entry_id(self, obj):
        return getattr(getattr(obj, "entry", None), "id", None)

    def get_entry_status(self, obj):
        return getattr(getattr(obj, "entry", None), "status", None)

    def get_exception(self, obj):
        exception = getattr(obj, "exception", None)
        if exception is None:
            return None
        exception.has_attachments = bool(getattr(obj, "has_exception_attachments", False))
        return self.exception_serializer_class(exception, context=self.context).data


class StudentExpectedDaySummarySerializer(BaseExpectedDaySummarySerializer):
    is_today = serializers.SerializerMethodField()
    exception_serializer_class = StudentExpectedDayExceptionSummarySerializer

    class Meta(BaseExpectedDaySummarySerializer.Meta):
        fields = [
            "id",
            "expected_date",
            "expected_hours",
            "status",
            "source_weekday",
            "source_type",
            "is_today",
            "has_entry",
            "entry_id",
            "entry_status",
            "exception",
        ]
        read_only_fields = fields

    def get_is_today(self, obj):
        return obj.expected_date == timezone.localdate()


class DirectorExpectedDaySummarySerializer(BaseExpectedDaySummarySerializer):
    exception_serializer_class = DirectorExpectedDayExceptionSummarySerializer


class DirectorExpectedDayEntrySummarySerializer(serializers.ModelSerializer):
    evidence_count = serializers.SerializerMethodField()

    class Meta:
        model = InternshipDailyLogEntry
        fields = [
            "id",
            "hours",
            "status",
            "submitted_at",
            "reviewed_at",
            "director_feedback",
            "evidence_count",
        ]
        read_only_fields = fields

    def get_evidence_count(self, obj):
        prefetched = getattr(obj, "_prefetched_objects_cache", {}).get("evidence_files")
        if prefetched is not None:
            return len(prefetched)
        return obj.evidence_files.count()


class DirectorOperationalExpectedDaySummarySerializer(DirectorExpectedDaySummarySerializer):
    entry = serializers.SerializerMethodField()

    class Meta(DirectorExpectedDaySummarySerializer.Meta):
        fields = DirectorExpectedDaySummarySerializer.Meta.fields + [
            "entry",
        ]
        read_only_fields = fields

    def get_entry(self, obj):
        entry = getattr(obj, "entry", None)
        if entry is None:
            return None
        return DirectorExpectedDayEntrySummarySerializer(entry, context=self.context).data


class CompanyExpectedDaySummarySerializer(BaseExpectedDaySummarySerializer):
    exception_serializer_class = CompanyExpectedDayExceptionSummarySerializer


class DirectorAssignmentOperationalDetailSerializer(AssignmentSerializer):
    student_summary = serializers.SerializerMethodField()
    company_summary = serializers.SerializerMethodField()
    internship_summary = serializers.SerializerMethodField()
    daily_log_summary = serializers.SerializerMethodField()
    expected_days = serializers.SerializerMethodField()
    final_evaluation_summary = serializers.SerializerMethodField()

    class Meta(AssignmentSerializer.Meta):
        fields = AssignmentSerializer.Meta.fields + [
            "student_summary",
            "company_summary",
            "internship_summary",
            "daily_log_summary",
            "expected_days",
            "final_evaluation_summary",
        ]
        read_only_fields = fields

    def get_student_summary(self, obj):
        student = self._student_user(obj)
        return {
            "id": getattr(student, "id", None),
            "full_name": self.get_student_full_name(obj),
            "email": self.get_student_email(obj),
            "student_number": self.get_student_number(obj),
        }

    def get_company_summary(self, obj):
        company = getattr(getattr(obj, "internship", None), "company", None)
        if company is None:
            return None
        return {
            "id": str(getattr(company, "uuid", "")) or None,
            "name": self.get_company_name(obj),
            "email": getattr(company, "company_email", "") or getattr(getattr(company, "user", None), "email", ""),
        }

    def get_internship_summary(self, obj):
        internship = getattr(obj, "internship", None)
        if internship is None:
            return None
        try:
            daily_log = obj.daily_log
            approved_minutes = int(getattr(daily_log, "approved_hours", 0) or 0) * 60
        except Exception:
            approved_minutes = 0
        return {
            "id": getattr(internship, "id", None),
            "title": getattr(internship, "title", ""),
            "location": getattr(internship, "location", ""),
            "course_name": self.get_course_name(obj),
            "start_date": getattr(internship, "final_start_date", None) or getattr(internship, "start_date", None),
            "end_date": getattr(internship, "final_end_date", None) or getattr(internship, "end_date", None),
            "expected_end_date": compute_remaining_projected_end_date(
                internship=internship,
                approved_minutes=approved_minutes,
                assignment=obj,
            ),
        }

    def get_daily_log_summary(self, obj):
        try:
            daily_log = obj.daily_log
        except InternshipDailyLog.DoesNotExist:
            return {
                "id": None,
                "status": "",
                "total_required_hours": 0,
                "submitted_hours": 0,
                "approved_hours": 0,
                "pending_hours": 0,
                "remaining_hours": 0,
                "execution_percentage": 0,
                "expected_days_count": obj.expected_log_days.count(),
                "submitted_expected_days_count": count_submitted_expected_days(obj),
                "approved_expected_days_count": count_approved_expected_days(obj),
                "missing_expected_days_count": count_missing_expected_days(obj),
            }
        total_required = int(daily_log.total_required_hours or 0)
        approved = int(daily_log.approved_hours or 0)
        submitted = int(daily_log.submitted_hours or 0)
        return {
            "id": daily_log.id,
            "status": daily_log.status,
            "total_required_hours": total_required,
            "submitted_hours": submitted,
            "approved_hours": approved,
            "pending_hours": max(0, submitted - approved),
            "remaining_hours": daily_log.get_remaining_hours(),
            "execution_percentage": round((approved / total_required) * 100, 1) if total_required > 0 else 0,
            "expected_days_count": daily_log.assignment.expected_log_days.count(),
            "submitted_expected_days_count": count_submitted_expected_days(daily_log.assignment),
            "approved_expected_days_count": count_approved_expected_days(daily_log.assignment),
            "missing_expected_days_count": count_missing_expected_days(daily_log.assignment),
        }

    def get_expected_days(self, obj):
        rows = getattr(obj, "_prefetched_objects_cache", {}).get("expected_log_days")
        if rows is None:
            rows = obj.expected_log_days.select_related("entry", "exception").prefetch_related("entry__evidence_files").order_by("expected_date", "id")
        return DirectorOperationalExpectedDaySummarySerializer(rows, many=True, context=self.context).data

    def get_final_evaluation_summary(self, obj):
        try:
            evaluation = obj.final_evaluation
        except InternshipFinalEvaluation.DoesNotExist:
            evaluation = None
        if evaluation is None:
            return None
        return DirectorFinalEvaluationSummarySerializer(evaluation, context=self.context).data


class DailyLogMeSerializer(serializers.ModelSerializer):
    assignment = serializers.SerializerMethodField()
    entries = serializers.SerializerMethodField()
    expected_days = serializers.SerializerMethodField()
    remaining_hours = serializers.SerializerMethodField()
    expected_days_count = serializers.SerializerMethodField()
    submitted_expected_days_count = serializers.SerializerMethodField()
    approved_expected_days_count = serializers.SerializerMethodField()
    missing_expected_days_count = serializers.SerializerMethodField()
    missing_expected_dates = serializers.SerializerMethodField()
    latest_missing_day_reminder = serializers.SerializerMethodField()
    last_reminder_sent_at = serializers.SerializerMethodField()
    escalation_threshold_reached = serializers.SerializerMethodField()
    daily_summary_report = serializers.SerializerMethodField()

    class Meta:
        model = InternshipDailyLog
        fields = [
            "id",
            "status",
            "assignment",
            "total_required_hours",
            "approved_hours",
            "submitted_hours",
            "remaining_hours",
            "expected_days",
            "expected_days_count",
            "submitted_expected_days_count",
            "approved_expected_days_count",
            "missing_expected_days_count",
            "missing_expected_dates",
            "latest_missing_day_reminder",
            "last_reminder_sent_at",
            "escalation_threshold_reached",
            "daily_summary_report",
            "entries",
            "created_at",
            "updated_at",
        ]

    def get_assignment(self, obj):
        assignment = obj.assignment
        internship = assignment.internship
        company = internship.company
        company_name = (
            getattr(company, "trade_name", "")
            or getattr(company, "legal_name", "")
            or getattr(company, "nome_empresa", "")
            or getattr(getattr(company, "user", None), "email", "")
        )
        approved_minutes = int(getattr(obj, "approved_hours", 0) or 0) * 60
        return {
            "id": assignment.id,
            "status": assignment.status,
            "proposed_at": assignment.proposed_at,
            "responded_at": assignment.responded_at,
            "archived_at": assignment.archived_at,
            "retention_expires_at": assignment.retention_expires_at,
            "company_name": company_name,
            "internship": {
                "id": internship.id,
                "title": internship.title,
                "location": internship.location,
                "start_date": internship.final_start_date or internship.start_date,
                "end_date": internship.final_end_date or internship.end_date,
                "expected_end_date": compute_remaining_projected_end_date(
                    internship=internship,
                    approved_minutes=approved_minutes,
                    assignment=assignment,
                ),
                "planning_readiness": get_internship_planning_readiness(internship=internship),
            },
        }

    def get_entries(self, obj):
        entries = obj.entries.annotate(evidence_count=models.Count("evidence_files", distinct=True)).order_by("-entry_date", "-updated_at")
        return DailyLogEntryListSerializer(entries, many=True).data

    def get_expected_days(self, obj):
        rows = getattr(obj.assignment, "_prefetched_objects_cache", {}).get("expected_log_days")
        if rows is None:
            rows = expected_day_summary_queryset(obj.assignment.expected_log_days.all())
        today = timezone.localdate()
        rows = [row for row in rows if row.expected_date <= today]
        return StudentExpectedDaySummarySerializer(rows, many=True, context=self.context).data

    def get_remaining_hours(self, obj):
        return obj.get_remaining_hours()

    def get_expected_days_count(self, obj):
        return obj.assignment.expected_log_days.count()

    def get_submitted_expected_days_count(self, obj):
        return count_submitted_expected_days(obj.assignment)

    def get_approved_expected_days_count(self, obj):
        return count_approved_expected_days(obj.assignment)

    def get_missing_expected_days_count(self, obj):
        return count_missing_expected_days(obj.assignment)

    def get_missing_expected_dates(self, obj):
        missing_days = obj.assignment.expected_log_days.filter(status="missing").order_by("expected_date")
        return [item.expected_date.isoformat() for item in missing_days[:10]]

    def get_latest_missing_day_reminder(self, obj):
        reminder = obj.assignment.daily_log_reminders.first()
        if reminder is None:
            return None
        return {
            "id": reminder.id,
            "reminder_type": reminder.reminder_type,
            "missing_count": reminder.missing_count,
            "sent_at": reminder.sent_at,
            "status": reminder.status,
        }

    def get_last_reminder_sent_at(self, obj):
        reminder = obj.assignment.daily_log_reminders.first()
        return getattr(reminder, "sent_at", None)

    def get_escalation_threshold_reached(self, obj):
        return self.get_missing_expected_days_count(obj) >= 3

    def get_daily_summary_report(self, obj):
        report = get_or_build_daily_summary_report(obj.assignment)
        return StudentDailySummaryReportSerializer(report, context=self.context).data


class StudentExpectedDayExceptionUpsertSerializer(serializers.Serializer):
    exception_type = serializers.ChoiceField(choices=InternshipExpectedDayException.TYPE_CHOICES)
    reason_code = serializers.ChoiceField(choices=InternshipExpectedDayException.REASON_CHOICES)
    student_note = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    requires_compensation = serializers.BooleanField(required=False, default=False)
    compensation_date = serializers.DateField(required=False, allow_null=True)


class StudentExpectedDayExceptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = InternshipExpectedDayException
        fields = [
            "id",
            "exception_type",
            "reason_code",
            "student_note",
            "requires_compensation",
            "compensation_date",
            "compensation_expected_day",
            "status",
            "submitted_at",
        ]
        read_only_fields = fields


class DirectorExpectedDayExceptionReviewSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=["approved", "rejected"])
    director_decision_note = serializers.CharField(required=False, allow_blank=True, allow_null=True)

    def validate(self, attrs):
        attrs["director_decision_note"] = (attrs.get("director_decision_note") or "").strip()
        return attrs


class DirectorExpectedDayExceptionSerializer(serializers.ModelSerializer):
    attachments = serializers.SerializerMethodField()

    class Meta:
        model = InternshipExpectedDayException
        fields = [
            "id",
            "exception_type",
            "reason_code",
            "status",
            "student_note",
            "director_decision_note",
            "requires_compensation",
            "compensation_date",
            "compensation_expected_day",
            "submitted_at",
            "reviewed_at",
            "attachments",
        ]
        read_only_fields = fields

    def get_attachments(self, obj):
        attachments = getattr(obj, "_prefetched_objects_cache", {}).get("attachments")
        if attachments is None:
            attachments = obj.attachments.all()
        return DirectorExpectedDayExceptionAttachmentSerializer(attachments, many=True, context=self.context).data


class DirectorExpectedDayExceptionListSerializer(serializers.ModelSerializer):
    has_attachments = serializers.BooleanField(read_only=True)
    expected_day = serializers.SerializerMethodField()
    assignment = serializers.SerializerMethodField()

    class Meta:
        model = InternshipExpectedDayException
        fields = [
            "id",
            "status",
            "exception_type",
            "reason_code",
            "student_note",
            "director_decision_note",
            "requires_compensation",
            "compensation_date",
            "compensation_expected_day",
            "submitted_at",
            "reviewed_at",
            "expected_day",
            "assignment",
            "has_attachments",
        ]
        read_only_fields = fields

    def get_expected_day(self, obj):
        expected_day = obj.expected_day
        return {
            "id": expected_day.id,
            "date": expected_day.expected_date,
            "status": expected_day.status,
        }

    def get_assignment(self, obj):
        assignment = obj.expected_day.assignment
        student = assignment.enrollment.student_profile.user
        company = assignment.internship.company
        company_name = (
            getattr(company, "trade_name", "")
            or getattr(company, "legal_name", "")
            or getattr(company, "nome_empresa", "")
        )
        student_name = (student.get_full_name() or "").strip() or student.email or "Aluno"
        return {
            "id": assignment.id,
            "student_name": student_name,
            "company_name": company_name,
            "internship_title": assignment.internship.title,
        }


class DailyLogEntryWriteSerializer(serializers.ModelSerializer):
    status = serializers.ChoiceField(
        choices=[
            InternshipDailyLogEntry.STATUS_DRAFT,
            InternshipDailyLogEntry.STATUS_SUBMITTED,
        ]
    )

    class Meta:
        model = InternshipDailyLogEntry
        fields = [
            "id",
            "entry_date",
            "hours",
            "source_type",
            "extraordinary_reason",
            "activities_summary",
            "observations_by_student",
            "status",
        ]
        read_only_fields = ["id"]

    def validate(self, attrs):
        request = self.context["request"]
        user = request.user
        instance = getattr(self, "instance", None)

        if instance and instance.status not in set(InternshipDailyLogEntry.STUDENT_EDITABLE_STATUSES):
            raise serializers.ValidationError({"status": "Só pode editar registos em rascunho, que necessitam de alterações ou reabertos."})

        daily_log = None
        if instance:
            daily_log = instance.daily_log
        else:
            daily_log = (
                InternshipDailyLog.objects.select_related(
                    "assignment",
                    "assignment__internship",
                    "assignment__enrollment__student_profile__user",
                )
                .filter(student=user, assignment__status=InternshipAssignment.STATUS_ACCEPTED)
                .order_by("-updated_at")
                .first()
            )

        if not daily_log:
            latest_daily_log = (
                InternshipDailyLog.objects.select_related("assignment")
                .filter(student=user)
                .order_by("-updated_at")
                .first()
            )
            if latest_daily_log is not None:
                ensure_assignment_not_closed(latest_daily_log.assignment)
            raise serializers.ValidationError({"assignment": "Não existe um diário de estágio ativo para este aluno."})

        if daily_log.student_id != user.id:
            raise serializers.ValidationError({"assignment": "Este diário não pertence ao aluno autenticado."})

        ensure_assignment_not_closed(daily_log.assignment)

        entry_date = attrs.get("entry_date", getattr(instance, "entry_date", None))
        source_type = attrs.get("source_type", getattr(instance, "source_type", InternshipDailyLogEntry.SOURCE_PLANNED))
        if entry_date is not None and entry_date > timezone.localdate():
            raise serializers.ValidationError({"entry_date": "Os registos futuros não podem ser submetidos."})
        if entry_date is not None:
            expected_day = (
                daily_log.assignment.expected_log_days.select_related("exception")
                .filter(expected_date=entry_date)
                .first()
            )
            if expected_day is not None:
                validate_expected_day_allows_daily_log(expected_day)
                attrs["expected_day"] = expected_day
                attrs["source_type"] = (
                    InternshipDailyLogEntry.SOURCE_COMPENSATION
                    if expected_day.source_type == InternshipExpectedLogDay.SOURCE_COMPENSATION
                    else InternshipDailyLogEntry.SOURCE_PLANNED
                )
            elif source_type != InternshipDailyLogEntry.SOURCE_EXTRAORDINARY:
                raise serializers.ValidationError(
                    {"entry_date": "Este dia não está disponível para registo planeado."}
                )
            else:
                reason = (attrs.get("extraordinary_reason", getattr(instance, "extraordinary_reason", "")) or "").strip()
                if not reason:
                    raise serializers.ValidationError(
                        {"extraordinary_reason": "Indique o motivo do registo extraordinário."}
                    )
                attrs["extraordinary_reason"] = reason
                attrs["expected_day"] = None
                attrs["source_type"] = InternshipDailyLogEntry.SOURCE_EXTRAORDINARY

        attrs["daily_log"] = daily_log
        attrs["assignment"] = daily_log.assignment
        return attrs

    def _raise_validation_error(self, caught):
        if isinstance(caught, DjangoValidationError):
            if hasattr(caught, "message_dict"):
                raise serializers.ValidationError(caught.message_dict)
            if hasattr(caught, "messages"):
                raise serializers.ValidationError({"non_field_errors": list(caught.messages)})
            raise serializers.ValidationError({"non_field_errors": [str(caught)]})

        if isinstance(caught, IntegrityError):
            raise serializers.ValidationError({"entry_date": "Já existe um registo para esta data nesta atribuição."})

        raise caught

    def create(self, validated_data):
        validated_data.pop("daily_log", None)
        validated_data.pop("assignment", None)
        daily_log = self.validated_data["daily_log"]
        assignment = self.validated_data["assignment"]
        try:
            return InternshipDailyLogEntry.objects.create(
                daily_log=daily_log,
                assignment=assignment,
                **validated_data,
            )
        except (DjangoValidationError, IntegrityError) as caught:
            self._raise_validation_error(caught)

    def update(self, instance, validated_data):
        validated_data.pop("daily_log", None)
        validated_data.pop("assignment", None)
        try:
            return super().update(instance, validated_data)
        except (DjangoValidationError, IntegrityError) as caught:
            self._raise_validation_error(caught)


class DailyLogEvidenceSerializer(serializers.ModelSerializer):
    file_url = serializers.SerializerMethodField()
    file_name = serializers.SerializerMethodField()
    uploaded_by = serializers.SerializerMethodField()

    class Meta:
        model = InternshipDailyLogEvidence
        fields = [
            "id",
            "file_url",
            "file_name",
            "file_type",
            "caption",
            "created_at",
            "uploaded_by",
        ]
        read_only_fields = fields

    def get_file_url(self, obj):
        request = self.context.get("request")
        if not getattr(obj, "file", None):
            return ""
        url = obj.file.url
        return request.build_absolute_uri(url) if request else url

    def get_file_name(self, obj):
        if not getattr(obj, "file", None):
            return ""
        return Path(obj.file.name).name

    def get_uploaded_by(self, obj):
        user = obj.uploaded_by
        if not user:
            return None
        full_name = (user.get_full_name() or "").strip() or user.email or "Utilizador"
        return {
            "id": user.id,
            "full_name": full_name,
        }


class FileAttachmentValidationMixin:
    # Kept as a thin compatibility shim around core.security.uploads. Subclasses
    # call `validate_attachment_file` and get back the file plus an
    # InternshipDailyLogEvidence.FILE_TYPE_* tag derived from the suffix.

    # Re-exported as class attributes for any external callers that introspect
    # these (e.g. test fixtures that iterate over `IMAGE_EXTENSIONS`).
    IMAGE_EXTENSIONS = IMAGE_KIND.suffixes
    DOCUMENT_EXTENSIONS = OFFICE_DOCUMENT_KIND.suffixes - IMAGE_KIND.suffixes
    MAX_FILE_SIZE = OFFICE_DOCUMENT_KIND.max_size

    def validate_attachment_file(self, value):
        validate_office_document_upload(value)
        suffix = Path(getattr(value, "name", "")).suffix.lower()
        if suffix in self.IMAGE_EXTENSIONS:
            detected_file_type = InternshipDailyLogEvidence.FILE_TYPE_IMAGE
        else:
            detected_file_type = InternshipDailyLogEvidence.FILE_TYPE_DOCUMENT
        value.name = f"{uuid4().hex}{suffix}"
        return value, detected_file_type


class DailyLogEvidenceUploadSerializer(FileAttachmentValidationMixin, serializers.ModelSerializer):

    class Meta:
        model = InternshipDailyLogEvidence
        fields = [
            "id",
            "file",
            "caption",
            "file_type",
            "created_at",
        ]
        read_only_fields = ["id", "file_type", "created_at"]

    def validate_file(self, value):
        value, detected_file_type = self.validate_attachment_file(value)
        self.context["detected_file_type"] = detected_file_type
        return value

    def validate(self, attrs):
        entry = self.context["entry"]
        user = self.context["request"].user

        if entry.daily_log.student_id != user.id:
            raise serializers.ValidationError({"detail": "Este registo não pertence ao aluno autenticado."})
        if entry.status not in set(InternshipDailyLogEntry.STUDENT_EDITABLE_STATUSES):
            raise serializers.ValidationError({"detail": "Este registo já não permite alterações."})

        attrs["entry"] = entry
        attrs["uploaded_by"] = user
        attrs["file_type"] = self.context.get("detected_file_type")
        return attrs

    def create(self, validated_data):
        return InternshipDailyLogEvidence.objects.create(**validated_data)


class StudentExpectedDayExceptionAttachmentUploadSerializer(FileAttachmentValidationMixin, serializers.ModelSerializer):
    class Meta:
        model = InternshipExpectedDayExceptionAttachment
        fields = [
            "id",
            "file",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]

    def validate_file(self, value):
        value, _detected_file_type = self.validate_attachment_file(value)
        return value

    def validate(self, attrs):
        exception = self.context["exception"]
        user = self.context["request"].user
        attrs["exception"] = exception
        attrs["uploaded_by"] = user
        return attrs

    def create(self, validated_data):
        return InternshipExpectedDayExceptionAttachment.objects.create(**validated_data)


class StudentExpectedDayExceptionAttachmentSerializer(serializers.ModelSerializer):
    file = serializers.SerializerMethodField()
    file_name = serializers.SerializerMethodField()

    class Meta:
        model = InternshipExpectedDayExceptionAttachment
        fields = [
            "id",
            "file",
            "file_name",
            "created_at",
        ]
        read_only_fields = fields

    def get_file(self, obj):
        request = self.context.get("request")
        if not getattr(obj, "file", None):
            return ""
        url = obj.file.url
        return request.build_absolute_uri(url) if request else url

    def get_file_name(self, obj):
        if not getattr(obj, "file", None):
            return ""
        return Path(obj.file.name).name


class DirectorExpectedDayExceptionAttachmentSerializer(StudentExpectedDayExceptionAttachmentSerializer):
    pass


class DirectorDailyLogEntryListSerializer(serializers.ModelSerializer):
    student = serializers.SerializerMethodField()
    assignment = serializers.SerializerMethodField()
    evidence_count = serializers.IntegerField(read_only=True)
    has_director_feedback = serializers.SerializerMethodField()
    reviewed_by_role = serializers.SerializerMethodField()
    validation_type = serializers.SerializerMethodField()

    class Meta:
        model = InternshipDailyLogEntry
        fields = [
            "id",
            "entry_date",
            "hours",
            "source_type",
            "extraordinary_reason",
            "status",
            "activities_summary",
            "observations_by_student",
            "director_feedback",
            "attendance_status",
            "updated_at",
            "reviewed_at",
            "reviewed_by_role",
            "validation_type",
            "evidence_count",
            "has_director_feedback",
            "student",
            "assignment",
        ]

    def get_student(self, obj):
        user = obj.daily_log.student
        full_name = (user.get_full_name() or "").strip() or getattr(user, "email", "") or "Aluno"
        return {
            "id": user.id,
            "full_name": full_name,
        }

    def get_assignment(self, obj):
        assignment = obj.assignment
        internship = assignment.internship
        company = internship.company
        company_name = getattr(company, "trade_name", "") or getattr(company, "legal_name", "") or getattr(company, "nome_empresa", "")
        missing_expected_days_count = count_missing_expected_days(assignment)
        return {
            "id": assignment.id,
            "internship_title": internship.title,
            "company_name": company_name,
            "course_name": internship.course.name,
            "school_year_code": assignment.enrollment.school_year.code,
            "missing_expected_days_count": missing_expected_days_count,
            "escalation_threshold_reached": missing_expected_days_count >= 3,
        }

    def get_has_director_feedback(self, obj):
        return bool((obj.director_feedback or "").strip())

    def get_reviewed_by_role(self, obj):
        return _validation_actor_role(getattr(obj, "reviewed_by", None))

    def get_validation_type(self, obj):
        return "operational_daily_log_validation" if getattr(obj, "reviewed_at", None) else None


class DirectorDailyLogEntryDetailSerializer(serializers.ModelSerializer):
    student = serializers.SerializerMethodField()
    assignment = serializers.SerializerMethodField()
    daily_log = serializers.SerializerMethodField()
    expected_days = serializers.SerializerMethodField()
    evidence_count = serializers.IntegerField(read_only=True)
    reviewed_by = serializers.SerializerMethodField()
    reviewed_by_role = serializers.SerializerMethodField()
    validation_type = serializers.SerializerMethodField()
    has_director_feedback = serializers.SerializerMethodField()
    evidences = serializers.SerializerMethodField()
    attendance_confirmed_by = serializers.SerializerMethodField()
    reopen_history = serializers.SerializerMethodField()

    class Meta:
        model = InternshipDailyLogEntry
        fields = [
            "id",
            "entry_date",
            "hours",
            "source_type",
            "extraordinary_reason",
            "status",
            "activities_summary",
            "observations_by_student",
            "submitted_at",
            "reviewed_at",
            "reviewed_by",
            "reviewed_by_role",
            "validation_type",
            "director_feedback",
            "attendance_status",
            "attendance_confirmed_at",
            "attendance_confirmed_by",
            "attendance_note",
            "reopen_history",
            "updated_at",
            "evidence_count",
            "has_director_feedback",
            "evidences",
            "student",
            "assignment",
            "daily_log",
            "expected_days",
        ]

    def get_student(self, obj):
        user = obj.daily_log.student
        full_name = (user.get_full_name() or "").strip() or getattr(user, "email", "") or "Aluno"
        return {
            "id": user.id,
            "full_name": full_name,
            "email": getattr(user, "email", ""),
        }

    def get_assignment(self, obj):
        assignment = obj.assignment
        internship = assignment.internship
        company = internship.company
        company_name = getattr(company, "trade_name", "") or getattr(company, "legal_name", "") or getattr(company, "nome_empresa", "")
        missing_expected_days_count = count_missing_expected_days(assignment)
        return {
            "id": assignment.id,
            "internship_title": internship.title,
            "company_name": company_name,
            "course_name": internship.course.name,
            "school_year_code": assignment.enrollment.school_year.code,
            "missing_expected_days_count": missing_expected_days_count,
            "escalation_threshold_reached": missing_expected_days_count >= 3,
            "internship": {
                "id": internship.id,
                "title": internship.title,
                "location": internship.location,
                "start_date": internship.start_date,
                "end_date": internship.end_date,
            },
        }

    def get_daily_log(self, obj):
        daily_log = obj.daily_log
        return {
            "id": daily_log.id,
            "status": daily_log.status,
            "total_required_hours": daily_log.total_required_hours,
            "submitted_hours": daily_log.submitted_hours,
            "approved_hours": daily_log.approved_hours,
            "remaining_hours": daily_log.get_remaining_hours(),
        }

    def get_expected_days(self, obj):
        rows = getattr(obj.assignment, "_prefetched_objects_cache", {}).get("expected_log_days")
        if rows is None:
            rows = expected_day_summary_queryset(obj.assignment.expected_log_days.all())
        return DirectorExpectedDaySummarySerializer(rows, many=True, context=self.context).data

    def get_reviewed_by(self, obj):
        user = obj.reviewed_by
        if not user:
            return None
        full_name = (user.get_full_name() or "").strip() or user.email or "Diretor"
        return {
            "id": user.id,
            "full_name": full_name,
        }

    def get_reviewed_by_role(self, obj):
        return _validation_actor_role(getattr(obj, "reviewed_by", None))

    def get_validation_type(self, obj):
        return "operational_daily_log_validation" if getattr(obj, "reviewed_at", None) else None

    def get_has_director_feedback(self, obj):
        return bool((obj.director_feedback or "").strip())

    def get_evidences(self, obj):
        evidences = getattr(obj, "_prefetched_objects_cache", {}).get("evidence_files")
        if evidences is None:
            evidences = obj.evidence_files.select_related("uploaded_by").all()
        return DailyLogEvidenceSerializer(evidences, many=True, context=self.context).data

    def get_attendance_confirmed_by(self, obj):
        user = obj.attendance_confirmed_by
        if not user:
            return None
        full_name = (user.get_full_name() or "").strip() or getattr(user, "email", "") or "Responsável"
        return {
            "id": user.id,
            "full_name": full_name,
            "role": getattr(user, "role", ""),
        }

    def get_reopen_history(self, obj):
        rows = getattr(obj, "_prefetched_objects_cache", {}).get("reopen_history")
        if rows is None:
            rows = obj.reopen_history.select_related("reopened_by").all()
        return DailyLogEntryReopenHistorySerializer(rows, many=True, context=self.context).data


class DailyLogEntryReopenHistorySerializer(serializers.ModelSerializer):
    reopened_by = serializers.SerializerMethodField()

    class Meta:
        model = DailyLogEntryReopenHistory
        fields = [
            "id",
            "previous_status",
            "new_status",
            "reason",
            "divergence_origin",
            "created_at",
            "reopened_by",
        ]

    def get_reopened_by(self, obj):
        user = obj.reopened_by
        if not user:
            return None
        full_name = (user.get_full_name() or "").strip() or getattr(user, "email", "") or "Diretor"
        return {"id": user.id, "full_name": full_name}


class DailyLogAttendanceConfirmSerializer(serializers.Serializer):
    """Operational attendance confirmation by company/tutor.

    ``attendance`` is the factual presence call. A note is required when the
    student is reported absent so the Course Director has context.
    """

    attendance = serializers.ChoiceField(
        choices=[
            InternshipDailyLogEntry.ATTENDANCE_PRESENT,
            InternshipDailyLogEntry.ATTENDANCE_ABSENT,
        ]
    )
    note = serializers.CharField(required=False, allow_blank=True, allow_null=True)

    def validate(self, attrs):
        note = (attrs.get("note") or "").strip()
        if attrs.get("attendance") == InternshipDailyLogEntry.ATTENDANCE_ABSENT and not note:
            raise serializers.ValidationError({"note": "Indique o motivo/observação da ausência."})
        attrs["note"] = note
        return attrs


class DirectorDailyLogReviewSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=["approved", "needs_changes"])
    director_feedback = serializers.CharField(required=False, allow_blank=True, allow_null=True)

    def validate(self, attrs):
        decision = attrs.get("decision")
        feedback = (attrs.get("director_feedback") or "").strip()
        if decision == "needs_changes" and not feedback:
            raise serializers.ValidationError({"director_feedback": "O feedback do diretor é obrigatório ao solicitar alterações."})
        attrs["director_feedback"] = feedback
        return attrs


class DirectorDailyLogBulkReviewSerializer(DirectorDailyLogReviewSerializer):
    entry_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        allow_empty=False,
    )

    def validate_entry_ids(self, value):
        normalized = []
        seen = set()
        for item in value:
            integer = int(item)
            if integer in seen:
                continue
            seen.add(integer)
            normalized.append(integer)
        if not normalized:
            raise serializers.ValidationError("Selecione pelo menos um registo.")
        return normalized


class DirectorDailyLogReopenSerializer(serializers.Serializer):
    """Payload para reabertura auditada de um registo já validado pelo DC.

    O motivo é obrigatório. ``divergence_origin`` é opcional e identifica a
    origem da divergência que motivou a reabertura (ex.: empresa reportou
    ausência), preservada na auditoria.
    """

    DIVERGENCE_ORIGIN_CHOICES = [
        "company_reported_absence",
        "director_correction",
        "other",
    ]

    reason = serializers.CharField()
    divergence_origin = serializers.ChoiceField(
        choices=DIVERGENCE_ORIGIN_CHOICES,
        required=False,
        allow_blank=True,
    )

    def validate_reason(self, value):
        reason = (value or "").strip()
        if not reason:
            raise serializers.ValidationError("O motivo da reabertura é obrigatório.")
        return reason


class CourseYearRequirementSerializer(serializers.ModelSerializer):
    course_name = serializers.CharField(source="course.name", read_only=True)

    class Meta:
        model = CourseYearRequirement
        fields = [
            "id",
            "course",
            "course_name",
            "academic_year",
            "required_minutes",
            "active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at", "course_name"]
