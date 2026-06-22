from django.utils import timezone
from django.contrib.auth import get_user_model
from rest_framework import serializers
from users.models import (
    Invitation,
    Invite,
    ClassGroup,
    Course,
    CurricularYear,
    DirectorCourse,
    DirectorProfile,
    DomainEvent,
    InstitutionProfile,
    Notification,
    InviteCourse,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupCourseDirectorAssignment,
    OperationalGroupMembership,
    SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    Turma,
)
from core import policies as policy
from users.utils.invitation_roles import (
    normalize_target_role,
    role_from_target,
    validate_legacy_email_for_target_role,
)
from users.utils.nif_validation import validate_portuguese_nif
from users.utils.student_identifiers import clean_student_display_name
from users.services.acting_context import get_allowed_acting_contexts, normalize_acting_context
from users.services.enrollments import resolve_student_academic_context
from users.services.notification_targets import (
    director_pending_daily_logs_url,
    director_pending_exceptions_url,
)
from users.services.notification_types import NotificationType
from .models import CompanyProfile


def validate_supported_curricular_year_value(value):
    if value not in SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES:
        raise serializers.ValidationError("Ano de escolaridade fora do âmbito SIGEE atual.")
    if not CurricularYear.objects.filter(value=value, is_active=True).exists():
        raise serializers.ValidationError("Ano de escolaridade inválido ou inativo.")
    return value


def _minutes_to_hours(value):
    minutes = int(value or 0)
    return round(minutes / 60, 2)


INTERNSHIP_STATUS_NO_INTERNSHIP = "no_internship"
INTERNSHIP_STATUS_PROPOSAL_PENDING = "proposal_pending"
INTERNSHIP_STATUS_ASSIGNED = "assigned"
INTERNSHIP_STATUS_IN_PROGRESS = "in_progress"
INTERNSHIP_STATUS_COMPLETED = "completed"

INTERNSHIP_STATUS_LABELS = {
    INTERNSHIP_STATUS_NO_INTERNSHIP: "Sem estágio",
    INTERNSHIP_STATUS_PROPOSAL_PENDING: "Proposta pendente",
    INTERNSHIP_STATUS_ASSIGNED: "Atribuído",
    INTERNSHIP_STATUS_IN_PROGRESS: "Em curso",
    INTERNSHIP_STATUS_COMPLETED: "Concluído",
}


class StudentPlacementContextMixin:
    def _placement_cache(self):
        cache = getattr(self, "_student_placement_cache", None)
        if cache is None:
            cache = {}
            self._student_placement_cache = cache
        return cache

    def _effective_year(self):
        year = self.context.get("effective_school_year")
        if year is not None:
            return year
        enrollment = self.context.get("current_enrollment")
        return getattr(enrollment, "school_year", None)

    def _last_interrupted_assignment(self, obj):
        from internships.models import InternshipAssignment

        cache = self._placement_cache()
        cache_key = ("last_interrupted_assignment", getattr(obj, "pk", None))
        if cache_key in cache:
            return cache[cache_key]

        year = self._effective_year()
        if not year:
            cache[cache_key] = None
            return None
        profile = getattr(obj, "student_profile", None)
        if not profile:
            cache[cache_key] = None
            return None
        assignment = (
            InternshipAssignment.objects.select_related(
                "internship",
                "internship__company",
                "enrollment__school_year",
            )
            .filter(
                enrollment__student_profile=profile,
                enrollment__school_year=year,
                status=InternshipAssignment.STATUS_INTERRUPTED,
            )
            .order_by("-interruption_decided_at", "-responded_at", "-proposed_at")
            .first()
        )
        cache[cache_key] = assignment
        return assignment

    def _build_reassignment_context(self, obj):
        from internships.services.progress_metrics import assignment_progress_snapshot

        cache = self._placement_cache()
        cache_key = ("reassignment_context", getattr(obj, "pk", None))
        if cache_key in cache:
            return cache[cache_key]

        assignment = self._last_interrupted_assignment(obj)
        if not assignment:
            cache[cache_key] = None
            return None

        progress = assignment_progress_snapshot(assignment)
        approved_minutes = int(progress.get("approved_minutes") or 0)
        required_minutes = int(progress.get("required_minutes") or 0)
        remaining_minutes = max(required_minutes - approved_minutes, 0)
        internship = getattr(assignment, "internship", None)
        company = getattr(internship, "company", None)
        context = {
            "assignment_id": str(assignment.id),
            "internship_id": str(getattr(internship, "id", "") or ""),
            "internship_title": getattr(internship, "title", "") or "",
            "company_id": str(getattr(company, "uuid", "") or ""),
            "company_name": (
                (getattr(company, "legal_name", "") or "").strip()
                or (getattr(company, "trade_name", "") or "").strip()
            ),
            "interruption_reason": assignment.interruption_reason or "",
            "interruption_requested_at": assignment.interruption_requested_at,
            "interruption_decided_at": assignment.interruption_decided_at or assignment.responded_at,
            "interruption_decision_note": assignment.interruption_decision_note or "",
            "approved_minutes": approved_minutes,
            "required_minutes": required_minutes,
            "remaining_minutes": remaining_minutes,
            "approved_hours": _minutes_to_hours(approved_minutes),
            "required_hours": _minutes_to_hours(required_minutes),
            "remaining_hours": _minutes_to_hours(remaining_minutes),
            "progress_source": progress.get("source") or "none",
        }
        cache[cache_key] = context
        return context

    def _internship_status_payload(self, obj):
        from internships.models import CandidateApplication, Internship, InternshipAssignment, InternshipPlacement

        cache = self._placement_cache()
        cache_key = ("internship_status", getattr(obj, "pk", None))
        if cache_key in cache:
            return cache[cache_key]

        year = self._effective_year()
        profile = getattr(obj, "student_profile", None)
        if not year or not profile:
            payload = {
                "code": INTERNSHIP_STATUS_NO_INTERNSHIP,
                "label": INTERNSHIP_STATUS_LABELS[INTERNSHIP_STATUS_NO_INTERNSHIP],
            }
            cache[cache_key] = payload
            return payload

        assignment = (
            InternshipAssignment.objects.select_related("internship")
            .filter(
                enrollment__student_profile=profile,
                enrollment__school_year=year,
                status__in=[
                    InternshipAssignment.STATUS_PROPOSED,
                    InternshipAssignment.STATUS_ACCEPTED,
                    InternshipAssignment.STATUS_INTERRUPTION_REQUESTED,
                    InternshipAssignment.STATUS_INTERRUPTED,
                    InternshipAssignment.STATUS_CLOSED_EARLY,
                    InternshipAssignment.STATUS_COMPLETED,
                ],
            )
            .order_by("-responded_at", "-proposed_at")
            .first()
        )
        today = timezone.localdate()
        if assignment:
            internship = getattr(assignment, "internship", None)
            if assignment.status == InternshipAssignment.STATUS_COMPLETED:
                code = INTERNSHIP_STATUS_COMPLETED
            elif assignment.status == InternshipAssignment.STATUS_ACCEPTED:
                final_start_date = getattr(internship, "final_start_date", None) or getattr(internship, "start_date", None)
                internship_status = getattr(internship, "status", "")
                if final_start_date and final_start_date > today and internship_status != Internship.STATUS_ACTIVE:
                    code = INTERNSHIP_STATUS_ASSIGNED
                elif final_start_date and final_start_date > today:
                    code = INTERNSHIP_STATUS_ASSIGNED
                else:
                    code = INTERNSHIP_STATUS_IN_PROGRESS
            elif assignment.status == InternshipAssignment.STATUS_PROPOSED:
                code = INTERNSHIP_STATUS_PROPOSAL_PENDING
            elif assignment.status in {
                InternshipAssignment.STATUS_INTERRUPTION_REQUESTED,
                InternshipAssignment.STATUS_INTERRUPTED,
                InternshipAssignment.STATUS_CLOSED_EARLY,
            }:
                code = INTERNSHIP_STATUS_IN_PROGRESS

            payload = {"code": code, "label": INTERNSHIP_STATUS_LABELS[code]}
            cache[cache_key] = payload
            return payload

        placement = (
            InternshipPlacement.objects.filter(student=obj, academic_year=getattr(year, "code", ""))
            .order_by("-created_at")
            .first()
        )
        if placement:
            if placement.status == InternshipPlacement.STATUS_FINISHED:
                code = INTERNSHIP_STATUS_COMPLETED
            elif placement.status == InternshipPlacement.STATUS_ACTIVE:
                code = INTERNSHIP_STATUS_IN_PROGRESS
            elif placement.status == InternshipPlacement.STATUS_PLANNED:
                code = INTERNSHIP_STATUS_ASSIGNED
            else:
                code = INTERNSHIP_STATUS_NO_INTERNSHIP
            payload = {"code": code, "label": INTERNSHIP_STATUS_LABELS[code]}
            cache[cache_key] = payload
            return payload

        has_application = CandidateApplication.objects.filter(
            student=obj,
            school_year=year,
            status__in=[
                CandidateApplication.STATUS_APPLIED,
                CandidateApplication.STATUS_SHORTLISTED,
            ],
        ).exists()
        code = INTERNSHIP_STATUS_PROPOSAL_PENDING if has_application else INTERNSHIP_STATUS_NO_INTERNSHIP
        payload = {"code": code, "label": INTERNSHIP_STATUS_LABELS[code]}
        cache[cache_key] = payload
        return payload


class InvitationSerializer(serializers.ModelSerializer):
    courses = serializers.ListField(child=serializers.IntegerField(), required=False, write_only=True)
    target_role = serializers.CharField(required=False, allow_blank=True)
    role = serializers.CharField(required=False, allow_blank=True)
    created_by_email = serializers.SerializerMethodField()
    status = serializers.SerializerMethodField()

    class Meta:
        model = Invitation
        fields = [
            "id",
            "email",
            "role",
            "target_role",
            "token",
            "accepted",
            "created_at",
            "expires_at",
            "revoked_at",
            "created_by",
            "created_by_email",
            "status",
            "courses",
        ]
        read_only_fields = ["token", "accepted", "created_at", "expires_at", "revoked_at", "created_by", "created_by_email"]

    def validate(self, attrs):
        role = (attrs.get("role") or "").strip().lower()
        target_role = (attrs.get("target_role") or "").strip().lower()
        normalized_target = normalize_target_role(role, target_role)
        if not normalized_target:
            raise serializers.ValidationError({"role": "Role é obrigatório."})

        normalized_role = role_from_target(normalized_target)
        if normalized_role not in dict(Invitation.ROLE_CHOICES):
            raise serializers.ValidationError({"role": "Role inválido."})
        if normalized_target not in dict(Invitation.TARGET_ROLE_CHOICES):
            raise serializers.ValidationError({"target_role": "Role inválido."})

        attrs["role"] = normalized_role
        attrs["target_role"] = normalized_target

        email = attrs.get("email") or ""
        valid, _, message = validate_legacy_email_for_target_role(email, normalized_target)
        if not valid:
            raise serializers.ValidationError({"email": message})

        return attrs

    def get_created_by_email(self, obj):
        user = getattr(obj, "created_by", None)
        return getattr(user, "email", "") if user else ""

    def get_status(self, obj):
        now = timezone.now()
        if getattr(obj, "accepted", False):
            return "accepted"
        expires_at = getattr(obj, "expires_at", None)
        if expires_at and expires_at <= now:
            return "expired"
        if getattr(obj, "revoked_at", None):
            return "revoked"
        return "pending"


class PreferredStaffContextSerializer(serializers.Serializer):
    preferred_staff_context = serializers.ChoiceField(
        choices=["director", "super_director"],
    )

    def validate_preferred_staff_context(self, value):
        request = self.context.get("request")
        user = getattr(request, "user", None)
        normalized = normalize_acting_context(value)
        allowed_contexts = get_allowed_acting_contexts(user)

        if not normalized or normalized not in allowed_contexts:
            raise serializers.ValidationError("O contexto selecionado não está disponível para este utilizador.")

        return normalized

class CompanyProfileValidationSerializer(serializers.ModelSerializer):
    class Meta:
        model = CompanyProfile
        fields = ["status", "rejection_reason"]

    def validate_status(self, value):
        value = value.upper()
        allowed = {CompanyProfile.STATUS_APPROVED, CompanyProfile.STATUS_REJECTED}
        if value not in allowed:
            raise serializers.ValidationError("Valor inválido. Use 'APPROVED' ou 'REJECTED'.")
        return value

    def update(self, instance, validated_data):
        previous_status = instance.status
        new_status = validated_data.get("status", instance.status)
        rejection_reason = (validated_data.get("rejection_reason") or "").strip()

        if new_status == CompanyProfile.STATUS_APPROVED:
            instance.status = CompanyProfile.STATUS_APPROVED
            instance.rejection_reason = ""
            instance.approved_at = timezone.now()
            instance.approved_by = self.context.get("request").user if self.context.get("request") else None
        elif new_status == CompanyProfile.STATUS_REJECTED:
            instance.status = CompanyProfile.STATUS_REJECTED
            instance.rejection_reason = rejection_reason or "Rejected by reviewer."
            instance.approved_at = None
            instance.approved_by = None
        instance.save(update_fields=["status", "rejection_reason", "approved_at", "approved_by"])

        return instance


class InviteSerializer(serializers.ModelSerializer):
    created_by_email = serializers.SerializerMethodField()
    course_ids = serializers.SerializerMethodField()

    class Meta:
        model = Invite
        fields = [
            "id",
            "email",
            "role",
            "target_role",
            "status",
            "expires_at",
            "created_by",
            "created_by_email",
            "created_at",
            "sent_at",
            "accepted_at",
            "accepted_by",
            "resend_count",
            "meta",
            "scope_course",
            "scope_school_year",
            "course_ids",
            "batch_id",
            "error_reason",
        ]
        read_only_fields = [
            "status",
            "created_by",
            "created_by_email",
            "created_at",
            "sent_at",
            "accepted_at",
            "accepted_by",
            "resend_count",
            "scope_course",
            "scope_school_year",
            "course_ids",
            "error_reason",
        ]

    def validate_role(self, value):
        if value not in dict(Invite.ROLE_CHOICES):
            raise serializers.ValidationError("Role inválido.")
        return value

    def get_created_by_email(self, obj):
        user = getattr(obj, "created_by", None)
        return getattr(user, "email", "") if user else ""

    def get_course_ids(self, obj):
        return list(InviteCourse.objects.filter(invite=obj).values_list("course_id", flat=True))


class StudentImportRowSerializer(serializers.Serializer):
    row_number = serializers.IntegerField(required=False)
    process_number = serializers.CharField()
    nif = serializers.CharField()
    class_group = serializers.CharField(required=False, allow_blank=True)
    curricular_year = serializers.IntegerField(required=False)
    email = serializers.EmailField(required=False)


class StudentImportPreviewRequestSerializer(serializers.Serializer):
    course_id = serializers.IntegerField()
    school_year = serializers.CharField(required=False, allow_blank=True)
    curricular_year = serializers.IntegerField(required=False, min_value=1)
    curricular_year_id = serializers.IntegerField(required=False, min_value=1)
    class_group_id = serializers.IntegerField(required=False, min_value=1)

    def validate_course_id(self, value):
        if not Course.objects.filter(pk=value, active=True).exists():
            raise serializers.ValidationError("Curso inválido.")
        return value

    def validate_curricular_year(self, value):
        return validate_supported_curricular_year_value(value)

    def validate_curricular_year_id(self, value):
        year = CurricularYear.objects.filter(pk=value, is_active=True).first()
        if not year:
            raise serializers.ValidationError("Ano de escolaridade inválido ou inativo.")
        validate_supported_curricular_year_value(year.value)
        return value


class StudentImportConfirmRequestSerializer(serializers.Serializer):
    course_id = serializers.IntegerField()
    school_year = serializers.CharField(required=False, allow_blank=True)
    curricular_year = serializers.IntegerField(required=False, min_value=1)
    curricular_year_id = serializers.IntegerField(required=False, min_value=1)
    class_group_id = serializers.IntegerField(required=False, min_value=1)
    preview_id = serializers.CharField(required=False, allow_blank=True)
    rows = StudentImportRowSerializer(many=True)

    def validate_course_id(self, value):
        if not Course.objects.filter(pk=value, active=True).exists():
            raise serializers.ValidationError("Curso inválido.")
        return value

    def validate_curricular_year(self, value):
        return validate_supported_curricular_year_value(value)

    def validate_curricular_year_id(self, value):
        year = CurricularYear.objects.filter(pk=value, is_active=True).first()
        if not year:
            raise serializers.ValidationError("Ano de escolaridade inválido ou inativo.")
        validate_supported_curricular_year_value(year.value)
        return value


class StudentListSerializer(StudentPlacementContextMixin, serializers.ModelSerializer):
    full_name = serializers.SerializerMethodField()
    display_name = serializers.SerializerMethodField()
    student_number = serializers.SerializerMethodField()
    nif = serializers.SerializerMethodField()
    course = serializers.SerializerMethodField()
    class_group = serializers.SerializerMethodField()
    curricular_year = serializers.SerializerMethodField()
    status = serializers.SerializerMethodField()
    school_year = serializers.SerializerMethodField()
    label = serializers.SerializerMethodField()
    placement_context = serializers.SerializerMethodField()
    internship_status = serializers.SerializerMethodField()
    internship_status_label = serializers.SerializerMethodField()
    last_interrupted_assignment = serializers.SerializerMethodField()

    class Meta:
        model = get_user_model()
        fields = [
            "id",
            "email",
            "full_name",
            "display_name",
            "student_number",
            "nif",
            "course",
            "class_group",
            "curricular_year",
            "status",
            "school_year",
            "label",
            "placement_context",
            "internship_status",
            "internship_status_label",
            "last_interrupted_assignment",
        ]

    def _details(self, obj):
        profile = getattr(obj, "student_profile", None)
        return getattr(profile, "details", None)

    def _current_enrollment(self, obj):
        profile = getattr(obj, "student_profile", None)
        enrollments = getattr(profile, "current_enrollments", None) if profile else None
        if enrollments:
            return enrollments[0]
        return None

    def _resolved_context(self, obj):
        enrollment = self._current_enrollment(obj)
        if enrollment:
            return {
                "course": getattr(enrollment, "course", None),
                "class_group": getattr(enrollment, "class_group", "") or "",
                "curricular_year": getattr(enrollment, "curricular_year", None),
                "school_year": getattr(getattr(enrollment, "school_year", None), "code", "") or "",
            }
        profile = getattr(obj, "student_profile", None)
        year = self._effective_year()
        if not profile or not year:
            return None
        resolved = resolve_student_academic_context(profile, year)
        return {
            "course": resolved.get("course"),
            "class_group": resolved.get("class_group", "") or "",
            "curricular_year": resolved.get("curricular_year"),
            "school_year": getattr(year, "code", "") or "",
        }

    def get_full_name(self, obj):
        return self.get_display_name(obj)

    def get_display_name(self, obj):
        details = self._details(obj)
        process_number = self.get_student_number(obj)
        if details and details.full_name:
            return clean_student_display_name(details.full_name, email=obj.email, process_number=process_number)
        name = (obj.get_full_name() or "").strip()
        cleaned = clean_student_display_name(name, email=obj.email, process_number=process_number)
        return cleaned or obj.username or obj.email or ""

    def get_student_number(self, obj):
        details = self._details(obj)
        if details and getattr(details, "student_number", ""):
            return details.student_number
        enrollment = self._current_enrollment(obj)
        if enrollment and getattr(enrollment.student_profile, "student_number", ""):
            return enrollment.student_profile.student_number
        profile = getattr(obj, "student_profile", None)
        return getattr(profile, "student_number", "") or ""

    def get_nif(self, obj):
        details = self._details(obj)
        return getattr(details, "nif", "") or ""

    def get_course(self, obj):
        context = self._resolved_context(obj)
        if context and context.get("course"):
            return context["course"].name
        details = self._details(obj)
        if details and getattr(details, "curso", ""):
            return details.curso
        profile = getattr(obj, "student_profile", None)
        if profile and getattr(profile, "course", None):
            return profile.course.name
        return getattr(profile, "curso", "") or ""

    def get_label(self, obj):
        name = self.get_full_name(obj)
        email = obj.email or ""
        if name and email:
            return f"{name} — {email}"
        return email or name or "Aluno"

    def get_class_group(self, obj):
        context = self._resolved_context(obj)
        if context and context.get("class_group"):
            return context["class_group"]
        profile = getattr(obj, "student_profile", None)
        return getattr(profile, "class_group", "") or ""

    def get_curricular_year(self, obj):
        context = self._resolved_context(obj)
        if context and context.get("curricular_year") is not None:
            return context["curricular_year"]
        profile = getattr(obj, "student_profile", None)
        return getattr(profile, "ano", None)

    def get_status(self, obj):
        enrollment = self._current_enrollment(obj)
        return getattr(enrollment, "status", "") if enrollment else ""

    def get_school_year(self, obj):
        context = self._resolved_context(obj)
        if context and context.get("school_year"):
            return context["school_year"]
        profile = getattr(obj, "student_profile", None)
        return getattr(profile, "school_year", "") or ""

    def get_placement_context(self, obj):
        return "reassignment" if self._build_reassignment_context(obj) else "initial"

    def get_internship_status(self, obj):
        return self._internship_status_payload(obj)["code"]

    def get_internship_status_label(self, obj):
        return self._internship_status_payload(obj)["label"]

    def get_last_interrupted_assignment(self, obj):
        context = self._build_reassignment_context(obj)
        if not context:
            return None
        return {
            "id": context["assignment_id"],
            "internship_title": context["internship_title"],
            "company_name": context["company_name"],
            "interruption_reason": context["interruption_reason"],
            "interruption_requested_at": context["interruption_requested_at"],
            "interruption_decided_at": context["interruption_decided_at"],
            "interruption_decision_note": context["interruption_decision_note"],
            "approved_minutes": context["approved_minutes"],
            "required_minutes": context["required_minutes"],
            "remaining_minutes": context["remaining_minutes"],
            "approved_hours": context["approved_hours"],
            "required_hours": context["required_hours"],
            "remaining_hours": context["remaining_hours"],
        }


class CourseSerializer(serializers.ModelSerializer):
    class Meta:
        model = Course
        fields = ["id", "name", "code", "final_curricular_year", "active", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]


class TurmaSerializer(serializers.ModelSerializer):
    course_name = serializers.CharField(source="course.name", read_only=True)
    course_code = serializers.CharField(source="course.code", read_only=True)
    occurrence_count = serializers.SerializerMethodField()
    last_school_year_code = serializers.SerializerMethodField()
    can_delete = serializers.SerializerMethodField()

    class Meta:
        model = Turma
        fields = [
            "id",
            "course",
            "course_name",
            "course_code",
            "code",
            "label",
            "is_active",
            "occurrence_count",
            "last_school_year_code",
            "can_delete",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "course_name",
            "course_code",
            "occurrence_count",
            "last_school_year_code",
            "can_delete",
            "created_at",
            "updated_at",
        ]

    def get_occurrence_count(self, obj):
        cached = getattr(obj, "_occurrence_count", None)
        if cached is not None:
            return cached
        return obj.occurrences.count()

    def get_last_school_year_code(self, obj):
        cached = getattr(obj, "_last_school_year_code", None)
        if cached is not None:
            return cached
        latest = obj.occurrences.select_related("school_year").order_by("-school_year__starts_on").first()
        return latest.school_year.code if latest else None

    def get_can_delete(self, obj):
        cached = getattr(obj, "_occurrence_count", None)
        if cached is not None:
            return cached == 0
        return not obj.occurrences.exists()

    def validate_code(self, value):
        value = (value or "").strip()
        if not value:
            raise serializers.ValidationError("Código da Turma é obrigatório.")
        return value

    def validate(self, attrs):
        course = attrs.get("course") or getattr(self.instance, "course", None)
        code = (attrs.get("code") or getattr(self.instance, "code", "") or "").strip()
        if course and code:
            queryset = Turma.objects.filter(course=course, code__iexact=code)
            if self.instance is not None:
                queryset = queryset.exclude(pk=self.instance.pk)
            if queryset.exists():
                raise serializers.ValidationError(
                    {"code": "Já existe uma Turma com este código neste curso."}
                )
        return attrs


class TurmaOccurrenceSerializer(serializers.ModelSerializer):
    school_year_code = serializers.CharField(source="school_year.code", read_only=True)
    school_year_starts_on = serializers.DateField(source="school_year.starts_on", read_only=True)
    school_year_status = serializers.CharField(source="school_year.status", read_only=True)
    course_name = serializers.CharField(source="course.name", read_only=True)
    course_code = serializers.CharField(source="course.code", read_only=True)

    class Meta:
        model = ClassGroup
        fields = [
            "id",
            "school_year",
            "school_year_code",
            "school_year_starts_on",
            "school_year_status",
            "course",
            "course_name",
            "course_code",
            "curricular_year",
            "code",
            "label",
            "is_active",
        ]


class ClassGroupSerializer(serializers.ModelSerializer):
    school_year_code = serializers.CharField(source="school_year.code", read_only=True)
    course_name = serializers.CharField(source="course.name", read_only=True)
    course_code = serializers.CharField(source="course.code", read_only=True)
    turma = serializers.PrimaryKeyRelatedField(queryset=Turma.objects.all(), required=False, allow_null=True)
    turma_code = serializers.CharField(source="turma.code", read_only=True)
    turma_label = serializers.CharField(source="turma.label", read_only=True)
    student_count = serializers.SerializerMethodField()
    current_director = serializers.SerializerMethodField()
    previous_placement_id = serializers.SerializerMethodField()
    next_placement_id = serializers.SerializerMethodField()

    class Meta:
        model = ClassGroup
        fields = [
            "id",
            "school_year",
            "school_year_code",
            "course",
            "course_name",
            "course_code",
            "turma",
            "turma_code",
            "turma_label",
            "curricular_year",
            "code",
            "label",
            "is_active",
            "student_count",
            "current_director",
            "previous_placement_id",
            "next_placement_id",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "school_year_code",
            "course_name",
            "course_code",
            "turma_code",
            "turma_label",
            "code",
            "label",
            "student_count",
            "current_director",
            "previous_placement_id",
            "next_placement_id",
            "created_at",
            "updated_at",
        ]

    def get_student_count(self, obj):
        # Prefer annotation when the view supplied one to avoid N+1.
        cached = getattr(obj, "_student_count", None)
        if cached is not None:
            return cached
        return obj.enrollments.filter(status=StudentEnrollment.STATUS_ENROLLED).count()

    def get_current_director(self, obj):
        assignment = (
            obj.director_assignments
            .filter(is_active=True, status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE)
            .select_related("director")
            .order_by("-assigned_at")
            .first()
        )
        if not assignment:
            return None
        director = assignment.director
        full_name = f"{director.first_name} {director.last_name}".strip() or director.email
        return {
            "id": director.id,
            "email": director.email,
            "full_name": full_name,
            "assignment_id": assignment.id,
        }

    def _sibling_placement(self, obj, *, direction):
        if not obj.turma_id or not obj.school_year_id:
            return None
        anchor = obj.school_year.starts_on
        qs = ClassGroup.objects.filter(turma_id=obj.turma_id).exclude(pk=obj.pk).select_related("school_year")
        if direction == "previous":
            qs = qs.filter(school_year__starts_on__lt=anchor).order_by("-school_year__starts_on")
        else:
            qs = qs.filter(school_year__starts_on__gt=anchor).order_by("school_year__starts_on")
        return qs.first()

    def get_previous_placement_id(self, obj):
        sibling = self._sibling_placement(obj, direction="previous")
        return sibling.id if sibling else None

    def get_next_placement_id(self, obj):
        sibling = self._sibling_placement(obj, direction="next")
        return sibling.id if sibling else None

    def validate_curricular_year(self, value):
        return validate_supported_curricular_year_value(value)

    def to_internal_value(self, data):
        # Accept legacy callers (tests, fixtures, external imports) that still
        # send ``code``/``label``: when no ``turma`` is supplied we resolve or
        # create the permanent Turma from (course, code) before any validator
        # runs. The fields themselves are read-only on the surface — annual
        # code/label are always recomputed by the model on save.
        raw_code = (data.get("code") if isinstance(data, dict) else None) or ""
        raw_label = (data.get("label") if isinstance(data, dict) else None) or ""
        attrs = super().to_internal_value(data)
        turma = attrs.get("turma")
        course = attrs.get("course") or getattr(self.instance, "course", None)
        curricular_year = attrs.get("curricular_year") or getattr(self.instance, "curricular_year", None)
        code = (raw_code or "").strip()
        label = (raw_label or "").strip()
        # Strip an unambiguous year prefix so the base Turma keeps the clean
        # identity ("2INFA" or "12INFA" + year=2 -> "INFA"). The PT secondary
        # convention maps internal years 1/2/3 to external 10/11/12.
        if curricular_year and code:
            candidates = [str(curricular_year)]
            if 1 <= curricular_year <= 3:
                candidates.append(str(curricular_year + 9))
            for prefix in candidates:
                if (
                    code.startswith(prefix)
                    and len(code) > len(prefix)
                    and not code[len(prefix)].isdigit()
                ):
                    code = code[len(prefix):].lstrip(".-_ ")
                    break
        if turma is None and course and code:
            turma, _ = Turma.objects.get_or_create(
                course=course,
                code=code,
                defaults={"label": label or code, "is_active": True},
            )
            attrs["turma"] = turma
        return attrs

    def validate(self, attrs):
        turma = attrs.get("turma") or getattr(self.instance, "turma", None)
        course = attrs.get("course") or getattr(self.instance, "course", None)
        if turma is None and not self.partial:
            raise serializers.ValidationError({"turma": "A turma base é obrigatória."})
        if turma is not None and course is not None and turma.course_id != course.id:
            raise serializers.ValidationError({"turma": "A turma base tem de pertencer ao mesmo curso."})
        return attrs


class DirectorSummarySerializer(serializers.ModelSerializer):
    email = serializers.EmailField(source="user.email", read_only=True)
    full_name = serializers.SerializerMethodField()
    is_active = serializers.BooleanField(read_only=True)
    user_is_active = serializers.BooleanField(source="user.is_active", read_only=True)
    deactivated_at = serializers.DateTimeField(read_only=True)
    deactivation_reason = serializers.CharField(read_only=True)
    deactivation_note = serializers.CharField(read_only=True)
    courses = serializers.SerializerMethodField()
    onboarding_interest_submitted = serializers.SerializerMethodField()
    preferred_course = serializers.SerializerMethodField()
    preferred_area_text = serializers.CharField(source="onboarding_preferred_area_text", read_only=True)
    onboarding_note = serializers.CharField(read_only=True)
    onboarding_submitted_at = serializers.DateTimeField(source="onboarding_interest_submitted_at", read_only=True)

    class Meta:
        model = DirectorProfile
        fields = [
            "id",
            "email",
            "full_name",
            "is_active",
            "user_is_active",
            "deactivated_at",
            "deactivation_reason",
            "deactivation_note",
            "courses",
            "onboarding_interest_submitted",
            "preferred_course",
            "preferred_area_text",
            "onboarding_note",
            "onboarding_submitted_at",
        ]

    def get_full_name(self, obj):
        user = getattr(obj, "user", None)
        if not user:
            return ""
        name = f"{user.first_name} {user.last_name}".strip()
        return name or user.email or ""

    def get_courses(self, obj):
        target_year = self.context.get("target_school_year")
        if not target_year:
            return []

        request = self.context.get("request")
        links = DirectorCourse.objects.filter(
            director=obj,
            school_year=target_year,
            is_active=True,
        ).select_related("course").order_by("course__name")

        data = []
        seen_course_ids = set()
        for link in links.distinct():
            course = getattr(link, "course", None)
            if not course or course.id in seen_course_ids:
                continue
            if (
                request
                and getattr(request.user, "is_staff", False) is False
                and getattr(request.user, "role", None) != "super_director"
                and not policy.can_manage_course(
                request.user,
                course.id,
                school_year=target_year.code,
                request=request,
                )
            ):
                continue
            seen_course_ids.add(course.id)
            data.append(
                {
                    "id": course.id,
                    "name": course.name,
                    "code": course.code,
                    "is_active": course.active,
                }
            )
        return data

    def get_onboarding_interest_submitted(self, obj):
        return bool(obj.onboarding_interest_submitted_at)

    def get_preferred_course(self, obj):
        course = getattr(obj, "onboarding_preferred_course", None)
        if not course:
            return None
        return {
            "id": course.id,
            "name": course.name,
            "code": course.code,
        }


class StudentEnrollmentSerializer(serializers.ModelSerializer):
    student_id = serializers.IntegerField(source="student_profile.user_id", read_only=True)
    student_email = serializers.EmailField(source="student_profile.user.email", read_only=True)
    student_name = serializers.SerializerMethodField()
    student_display_name = serializers.SerializerMethodField()
    student_number = serializers.SerializerMethodField()
    student_label = serializers.SerializerMethodField()
    nif = serializers.SerializerMethodField()
    school_year = serializers.CharField(source="school_year.code", read_only=True)
    school_year_id = serializers.IntegerField(source="school_year.id", read_only=True)
    course_name = serializers.CharField(source="course.name", read_only=True)
    previous_course_name = serializers.CharField(source="previous_course.name", read_only=True)
    class_group_ref_id = serializers.IntegerField(source="class_group_ref.id", read_only=True)
    class_group_label = serializers.CharField(source="class_group_ref.label", read_only=True)

    class Meta:
        model = StudentEnrollment
        fields = [
            "id",
            "student_profile",
            "student_id",
            "student_email",
            "student_name",
            "student_display_name",
            "student_number",
            "student_label",
            "nif",
            "school_year",
            "school_year_id",
            "course",
            "course_name",
            "class_group",
            "class_group_ref_id",
            "class_group_label",
            "curricular_year",
            "required_total_minutes",
            "status",
            "enrolled_at",
            "completed_at",
            "dropped_out_at",
            "dropout_reason",
            "previous_course",
            "previous_course_name",
            "changed_course_at",
            "changed_course_by",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_student_name(self, obj):
        return self.get_student_display_name(obj)

    def get_student_display_name(self, obj):
        details = getattr(getattr(obj, "student_profile", None), "details", None)
        process_number = self.get_student_number(obj)
        user = getattr(getattr(obj, "student_profile", None), "user", None)
        email = getattr(user, "email", "") if user else ""
        if details and getattr(details, "full_name", ""):
            return clean_student_display_name(details.full_name, email=email, process_number=process_number)
        if user:
            name = clean_student_display_name((user.get_full_name() or "").strip(), email=email, process_number=process_number)
            return name or user.email or ""
        return ""

    def get_student_number(self, obj):
        details = getattr(getattr(obj, "student_profile", None), "details", None)
        if details and getattr(details, "student_number", ""):
            return details.student_number
        return getattr(getattr(obj, "student_profile", None), "student_number", "") or ""

    def get_student_label(self, obj):
        name = self.get_student_name(obj)
        email = getattr(getattr(obj, "student_profile", None), "user", None)
        email_value = getattr(email, "email", "") if email else ""
        if name and email_value:
            return f"{name} — {email_value}"
        return email_value or name or "Estudante"

    def get_nif(self, obj):
        details = getattr(getattr(obj, "student_profile", None), "details", None)
        return getattr(details, "nif", "") or ""


class StudentEnrollmentWriteSerializer(serializers.ModelSerializer):
    student_id = serializers.IntegerField(write_only=True, required=False)
    school_year_id = serializers.PrimaryKeyRelatedField(
        source="school_year",
        queryset=SchoolYear.objects.all(),
    )
    course = serializers.PrimaryKeyRelatedField(queryset=Course.objects.filter(active=True))
    class_group = serializers.CharField(required=False, allow_blank=True, trim_whitespace=True, write_only=True)
    class_group_ref_id = serializers.PrimaryKeyRelatedField(
        source="class_group_ref",
        queryset=ClassGroup.objects.filter(is_active=True),
    )
    curricular_year = serializers.IntegerField(min_value=1)
    status = serializers.ChoiceField(choices=StudentEnrollment.STATUS_CHOICES)

    class Meta:
        model = StudentEnrollment
        fields = [
            "student_id",
            "school_year_id",
            "course",
            "class_group",
            "class_group_ref_id",
            "curricular_year",
            "status",
        ]

    def validate_student_id(self, value):
        if not get_user_model().objects.filter(pk=value, role="student").exists():
            raise serializers.ValidationError("Estudante inválido.")
        return value

    def validate(self, attrs):
        request = self.context.get("request")
        instance = getattr(self, "instance", None)

        if instance is None and not attrs.get("student_id"):
            raise serializers.ValidationError({"student_id": "Estudante é obrigatório."})

        school_year = attrs.get("school_year") or getattr(instance, "school_year", None)
        course = attrs.get("course") or getattr(instance, "course", None)
        manual_class_group = (attrs.get("class_group") or "").strip()
        if manual_class_group:
            raise serializers.ValidationError({"class_group": "A turma deve ser selecionada na plataforma."})
        curricular_year = attrs.get("curricular_year")
        if curricular_year is None and instance is not None:
            curricular_year = instance.curricular_year

        if curricular_year is None:
            raise serializers.ValidationError({"curricular_year": "Ano de escolaridade é obrigatório."})
        try:
            validate_supported_curricular_year_value(int(curricular_year))
        except serializers.ValidationError as exc:
            raise serializers.ValidationError({"curricular_year": exc.detail})

        if request and request.user and not request.user.is_staff:
            from core import policies as policy
            from users.services.acting_context import SUPER_DIRECTOR_CONTEXT, get_request_acting_context

            if get_request_acting_context(request, request.user) != SUPER_DIRECTOR_CONTEXT:
                raise serializers.ValidationError({"detail": "Sem permissões para gerir matrículas."})
            if not school_year or not course or not policy.can_manage_course(
                request.user,
                course.id,
                school_year=school_year.code,
                request=request,
            ):
                raise serializers.ValidationError({"course": "Curso fora do seu âmbito operacional."})

        student_profile = getattr(instance, "student_profile", None)
        student_id = attrs.get("student_id")
        if student_profile is None and student_id:
            student_user = get_user_model().objects.filter(pk=student_id, role="student").first()
            student_profile, _ = StudentProfile.objects.get_or_create(user=student_user)
            attrs["student_profile"] = student_profile
        elif student_profile is not None:
            attrs["student_profile"] = student_profile

        if not attrs.get("student_profile"):
            raise serializers.ValidationError({"student_id": "Estudante inválido."})

        class_group_ref = attrs.get("class_group_ref")
        if not class_group_ref:
            raise serializers.ValidationError({"class_group_ref_id": "Selecione uma turma existente."})
        if (
            class_group_ref.school_year_id != getattr(school_year, "id", None)
            or class_group_ref.course_id != getattr(course, "id", None)
            or class_group_ref.curricular_year != int(curricular_year)
        ):
            raise serializers.ValidationError({"class_group_ref_id": "Turma fora do curso, ano letivo ou ano de escolaridade."})
        class_group = class_group_ref.code

        duplicate_qs = StudentEnrollment.objects.filter(
            student_profile=attrs["student_profile"],
            school_year=school_year,
        )
        if instance is not None:
            duplicate_qs = duplicate_qs.exclude(pk=instance.pk)
        if duplicate_qs.exists():
            raise serializers.ValidationError({"school_year_id": "Já existe matrícula para este estudante neste ano letivo."})

        attrs["class_group"] = class_group
        return attrs

    def create(self, validated_data):
        validated_data.pop("student_id", None)
        return StudentEnrollment.objects.create(**validated_data)

    def update(self, instance, validated_data):
        validated_data.pop("student_id", None)
        for field in ["school_year", "course", "class_group", "class_group_ref", "curricular_year", "status"]:
            if field in validated_data:
                setattr(instance, field, validated_data[field])
        instance.save()
        return instance


class StudentEnrollmentRenewalSerializer(serializers.Serializer):
    student_id = serializers.IntegerField()
    previous_enrollment_id = serializers.IntegerField()
    school_year_id = serializers.PrimaryKeyRelatedField(
        source="school_year",
        queryset=SchoolYear.objects.all(),
    )
    course = serializers.PrimaryKeyRelatedField(queryset=Course.objects.filter(active=True))
    class_group = serializers.CharField(required=False, allow_blank=True, trim_whitespace=True, write_only=True)
    class_group_ref_id = serializers.PrimaryKeyRelatedField(
        source="class_group_ref",
        queryset=ClassGroup.objects.filter(is_active=True),
    )
    curricular_year = serializers.IntegerField(min_value=1)
    status = serializers.ChoiceField(
        choices=StudentEnrollment.STATUS_CHOICES,
        default=StudentEnrollment.STATUS_ENROLLED,
    )
    continuation_assignment_id = serializers.UUIDField(required=False, allow_null=True)
    continuation_status = serializers.ChoiceField(
        choices=["pending", "approved", "rejected"],
        required=False,
        allow_blank=True,
    )
    continuation_note = serializers.CharField(required=False, allow_blank=True, trim_whitespace=True)

    def validate_student_id(self, value):
        if not get_user_model().objects.filter(pk=value, role="student").exists():
            raise serializers.ValidationError("Estudante inválido.")
        return value

    def validate_curricular_year(self, value):
        return validate_supported_curricular_year_value(value)

    def validate(self, attrs):
        student_id = attrs["student_id"]
        previous_enrollment = (
            StudentEnrollment.objects.select_related("student_profile", "student_profile__user", "school_year", "course")
            .filter(pk=attrs["previous_enrollment_id"])
            .first()
        )
        if not previous_enrollment:
            raise serializers.ValidationError({"previous_enrollment_id": "Matrícula anterior inválida."})
        if previous_enrollment.student_profile.user_id != student_id:
            raise serializers.ValidationError({"student_id": "A matrícula anterior não pertence a este estudante."})

        school_year = attrs["school_year"]
        course = attrs["course"]
        curricular_year = attrs["curricular_year"]
        manual_class_group = (attrs.get("class_group") or "").strip()
        if manual_class_group:
            raise serializers.ValidationError({"class_group": "A turma deve ser selecionada na plataforma."})
        if previous_enrollment.school_year_id == school_year.id:
            raise serializers.ValidationError({"school_year_id": "Selecione um ano letivo diferente da matrícula anterior."})

        if StudentEnrollment.objects.filter(student_profile=previous_enrollment.student_profile, school_year=school_year).exists():
            raise serializers.ValidationError({"school_year_id": "Já existe matrícula para este estudante neste ano letivo."})

        class_group_ref = attrs.get("class_group_ref")
        if not class_group_ref:
            raise serializers.ValidationError({"class_group_ref_id": "Selecione uma turma existente."})
        if (
            class_group_ref.school_year_id != school_year.id
            or class_group_ref.course_id != course.id
            or class_group_ref.curricular_year != int(curricular_year)
        ):
            raise serializers.ValidationError({"class_group_ref_id": "Turma fora do curso, ano letivo ou ano de escolaridade."})

        previous_assignment = None
        continuation_assignment_id = attrs.get("continuation_assignment_id")
        if continuation_assignment_id:
            from internships.models import InternshipAssignment

            previous_assignment = (
                InternshipAssignment.objects.select_related("enrollment")
                .filter(pk=continuation_assignment_id, enrollment=previous_enrollment)
                .first()
            )
            if not previous_assignment:
                raise serializers.ValidationError({"continuation_assignment_id": "Atribuição anterior inválida."})
            allowed_statuses = {
                InternshipAssignment.STATUS_ACCEPTED,
                InternshipAssignment.STATUS_INTERRUPTED,
                InternshipAssignment.STATUS_CLOSED_EARLY,
                InternshipAssignment.STATUS_COMPLETED,
            }
            if previous_assignment.status not in allowed_statuses:
                raise serializers.ValidationError(
                    {"continuation_assignment_id": "A atribuição anterior não permite decisão de continuidade."}
                )

        attrs["previous_enrollment"] = previous_enrollment
        attrs["previous_assignment"] = previous_assignment
        attrs["class_group"] = class_group_ref.code
        attrs["continuation_status"] = (attrs.get("continuation_status") or "").strip() or None
        attrs["continuation_note"] = attrs.get("continuation_note") or ""
        return attrs


class StudentInviteHistorySerializer(serializers.ModelSerializer):
    course_name = serializers.CharField(source="scope_course.name", read_only=True)

    class Meta:
        model = Invite
        fields = [
            "id",
            "status",
            "created_at",
            "sent_at",
            "accepted_at",
            "expires_at",
            "scope_school_year",
            "course_name",
            "meta",
        ]
        read_only_fields = fields


class StudentDetailSerializer(StudentPlacementContextMixin, serializers.ModelSerializer):
    full_name = serializers.SerializerMethodField()
    display_name = serializers.SerializerMethodField()
    student_number = serializers.SerializerMethodField()
    nif = serializers.SerializerMethodField()
    current_enrollment = serializers.SerializerMethodField()
    enrollment_history = serializers.SerializerMethodField()
    invite_history = serializers.SerializerMethodField()
    placement_context = serializers.SerializerMethodField()
    last_interrupted_assignment = serializers.SerializerMethodField()
    reassignment_context = serializers.SerializerMethodField()

    class Meta:
        model = get_user_model()
        fields = [
            "email",
            "full_name",
            "display_name",
            "student_number",
            "nif",
            "current_enrollment",
            "enrollment_history",
            "invite_history",
            "placement_context",
            "last_interrupted_assignment",
            "reassignment_context",
        ]
        read_only_fields = fields

    def _details(self, obj):
        profile = getattr(obj, "student_profile", None)
        return getattr(profile, "details", None)

    def get_full_name(self, obj):
        return self.get_display_name(obj)

    def get_display_name(self, obj):
        details = self._details(obj)
        process_number = self.get_student_number(obj)
        if details and details.full_name:
            return clean_student_display_name(details.full_name, email=obj.email, process_number=process_number)
        name = clean_student_display_name((obj.get_full_name() or "").strip(), email=obj.email, process_number=process_number)
        return name or obj.email or ""

    def get_student_number(self, obj):
        details = self._details(obj)
        if details and getattr(details, "student_number", ""):
            return details.student_number
        profile = getattr(obj, "student_profile", None)
        return getattr(profile, "student_number", "") or ""

    def get_nif(self, obj):
        details = self._details(obj)
        return getattr(details, "nif", "") or ""

    def get_current_enrollment(self, obj):
        enrollment = self.context.get("current_enrollment")
        if not enrollment:
            return None
        return StudentEnrollmentSerializer(enrollment, context=self.context).data

    def get_enrollment_history(self, obj):
        history = self.context.get("enrollment_history") or []
        return StudentEnrollmentSerializer(history, many=True, context=self.context).data

    def get_invite_history(self, obj):
        invites = self.context.get("invite_history") or []
        return StudentInviteHistorySerializer(invites, many=True, context=self.context).data

    def get_placement_context(self, obj):
        return "reassignment" if self._build_reassignment_context(obj) else "initial"

    def get_last_interrupted_assignment(self, obj):
        context = self._build_reassignment_context(obj)
        if not context:
            return None
        return {
            "id": context["assignment_id"],
            "internship_title": context["internship_title"],
            "company_name": context["company_name"],
            "interruption_reason": context["interruption_reason"],
            "interruption_requested_at": context["interruption_requested_at"],
            "interruption_decided_at": context["interruption_decided_at"],
            "interruption_decision_note": context["interruption_decision_note"],
            "approved_minutes": context["approved_minutes"],
            "required_minutes": context["required_minutes"],
            "remaining_minutes": context["remaining_minutes"],
            "approved_hours": context["approved_hours"],
            "required_hours": context["required_hours"],
            "remaining_hours": context["remaining_hours"],
        }

    def get_reassignment_context(self, obj):
        return self._build_reassignment_context(obj)


class StudentAdministrativeUpdateSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=255, required=False, allow_blank=True)
    student_number = serializers.CharField(max_length=20, required=False, allow_blank=True)
    nif = serializers.CharField(max_length=20, required=False, allow_blank=True)

    def validate_full_name(self, value):
        return " ".join((value or "").strip().split())

    def validate_student_number(self, value):
        value = (value or "").strip()
        if value and not value.isdigit():
            raise serializers.ValidationError("Número de processo inválido.")
        return value

    def validate_nif(self, value):
        value = (value or "").strip()
        if not value:
            return ""
        try:
            return validate_portuguese_nif(value)
        except Exception as exc:
            messages = getattr(exc, "messages", None)
            raise serializers.ValidationError(messages[0] if messages else str(exc))


class DomainEventSerializer(serializers.ModelSerializer):
    actor = serializers.SerializerMethodField()
    actor_email = serializers.SerializerMethodField()
    actor_name = serializers.SerializerMethodField()
    scope_school_year = serializers.SerializerMethodField()
    scope_school_year_label = serializers.SerializerMethodField()
    scope_course = serializers.SerializerMethodField()
    scope_course_label = serializers.SerializerMethodField()

    class Meta:
        model = DomainEvent
        fields = [
            "id",
            "event_type",
            "occurred_at",
            "actor",
            "actor_email",
            "actor_name",
            "entity_type",
            "entity_id",
            "scope_school_year",
            "scope_school_year_label",
            "scope_course",
            "scope_course_label",
            "metadata",
        ]

    def get_actor(self, obj):
        return obj.actor_id

    def get_actor_email(self, obj):
        actor = getattr(obj, "actor", None)
        return getattr(actor, "email", None)

    def get_actor_name(self, obj):
        actor = getattr(obj, "actor", None)
        if not actor:
            return None
        full_name = (actor.get_full_name() or "").strip()
        return full_name or None

    def get_scope_school_year(self, obj):
        return obj.scope_school_year_id

    def get_scope_school_year_label(self, obj):
        year = getattr(obj, "scope_school_year", None)
        return getattr(year, "code", None)

    def get_scope_course(self, obj):
        return obj.scope_course_id

    def get_scope_course_label(self, obj):
        course = getattr(obj, "scope_course", None)
        if not course:
            return None
        return (course.code or "").strip() or (course.name or None)


class InstitutionProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = InstitutionProfile
        fields = [
            "institution_name",
            "short_name",
            "platform_name",
            "country",
            "language",
            "timezone",
            "public_domain",
            "phone",
            "institutional_email",
            "support_email",
            "address",
            "logo_url",
            "primary_color",
            "secondary_color",
            "website",
            "privacy_policy_url",
            "terms_url",
            "updated_at",
        ]
        read_only_fields = ["updated_at"]


class NotificationSerializer(serializers.ModelSerializer):
    link = serializers.SerializerMethodField()
    target_url = serializers.SerializerMethodField()
    metadata = serializers.SerializerMethodField()

    def _is_invalid_actionable(self, obj):
        invalid_ids = self.context.get("invalid_actionable_notification_ids") or set()
        return obj.id in invalid_ids

    def get_link(self, obj):
        return "" if self._is_invalid_actionable(obj) else self._normalized_link(obj)

    def get_target_url(self, obj):
        return "" if self._is_invalid_actionable(obj) else self._normalized_link(obj)

    def _normalized_link(self, obj):
        link = obj.link or ""
        assignment_id = (obj.metadata or {}).get("assignment_id")
        if not assignment_id or not link.startswith("/director/assignments/"):
            return link
        if obj.type == NotificationType.PENDING_DAILY_LOG_REVIEW:
            return director_pending_daily_logs_url(assignment_id)
        if obj.type == NotificationType.PENDING_EXCEPTION:
            return director_pending_exceptions_url(assignment_id)
        return link

    def get_metadata(self, obj):
        metadata = dict(obj.metadata or {})
        if self._is_invalid_actionable(obj):
            metadata["notification_delivery"] = "historical"
        return metadata

    class Meta:
        model = Notification
        fields = [
            "id",
            "type",
            "title",
            "message",
            "link",
            "target_url",
            "metadata",
            "is_read",
            "created_at",
            "read_at",
            "deleted_at",
        ]
        read_only_fields = fields


class SchoolYearAdminSerializer(serializers.ModelSerializer):
    class Meta:
        model = SchoolYear
        fields = ["id", "code", "starts_on", "ends_on", "status", "created_at", "updated_at"]


class SchoolYearSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = SchoolYear
        fields = ["id", "code", "status", "starts_on", "ends_on"]


class CurricularYearSerializer(serializers.ModelSerializer):
    class Meta:
        model = CurricularYear
        fields = ["id", "value", "label", "is_active", "ordering"]


class OperationalGroupSerializer(serializers.ModelSerializer):
    directors = serializers.SerializerMethodField()
    courses = serializers.SerializerMethodField()
    supervisor_count = serializers.SerializerMethodField()
    director_count = serializers.SerializerMethodField()
    course_count = serializers.SerializerMethodField()

    class Meta:
        model = OperationalGroup
        fields = [
            "id",
            "name",
            "description",
            "is_active",
            "supervisor_count",
            "director_count",
            "course_count",
            "directors",
            "courses",
            "created_at",
            "updated_at",
        ]

    def _memberships(self, obj):
        memberships = getattr(obj, "_prefetched_objects_cache", {}).get("memberships")
        if memberships is None:
            memberships = obj.memberships.select_related("user").all()
        return list(memberships)

    def _group_courses(self, obj):
        links = getattr(obj, "_prefetched_objects_cache", {}).get("group_courses")
        if links is None:
            links = obj.group_courses.select_related("course").all()
        return list(links)

    def get_directors(self, obj):
        items = []
        for membership in self._memberships(obj):
            if membership.role_in_group != OperationalGroupMembership.ROLE_DIRECTOR:
                continue
            user = getattr(membership, "user", None)
            if not user:
                continue
            items.append(
                {
                    "id": user.id,
                    "email": user.email,
                    "full_name": (user.get_full_name() or "").strip() or user.email,
                }
            )
        return items

    def _scope_school_year(self):
        # Annual scope is supplied by the view via context. Falls back to the
        # currently active school year for direct serializer use (tests, etc.).
        school_year = self.context.get("school_year")
        if school_year is not None:
            return school_year
        from users.utils.school_years import (
            ActiveSchoolYearResolutionError,
            get_active_school_year,
        )
        try:
            return get_active_school_year()
        except ActiveSchoolYearResolutionError:
            return None

    def get_courses(self, obj):
        items = []
        scope_school_year = self._scope_school_year()
        for link in self._group_courses(obj):
            course = getattr(link, "course", None)
            if not course:
                continue
            curricular_years = getattr(link, "_prefetched_objects_cache", {}).get("curricular_years")
            if curricular_years is None:
                curricular_years = link.curricular_years.all()
            assignments = getattr(link, "_prefetched_objects_cache", {}).get("director_assignments")
            if assignments is None:
                assignments = list(
                    link.director_assignments.select_related("curricular_year", "director", "class_group").all()
                )
            active_by_class_group = {}
            history_by_class_group = {}
            for assignment in assignments:
                class_group_id = assignment.class_group_id
                if not class_group_id:
                    continue
                history_by_class_group.setdefault(class_group_id, []).append(assignment)
                if assignment.is_active and assignment.status == OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE:
                    active_by_class_group[class_group_id] = assignment

            class_group_qs = ClassGroup.objects.filter(
                course=course,
                is_active=True,
                curricular_year__in=SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES,
            )
            if scope_school_year is not None:
                class_group_qs = class_group_qs.filter(school_year=scope_school_year)
            class_groups = class_group_qs.order_by("curricular_year", "code", "id")
            class_directors = []
            active_years_by_value = {
                item.value: item
                for item in CurricularYear.objects.filter(
                    value__in=SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES,
                    is_active=True,
                )
            }
            for class_group in class_groups:
                active_assignment = active_by_class_group.get(class_group.id)
                history = history_by_class_group.get(class_group.id, [])
                year = active_years_by_value.get(class_group.curricular_year)
                director = getattr(active_assignment, "director", None) if active_assignment else None
                state = "active" if active_assignment else ("unassigned_standby" if history else "never_assigned")
                directors = []
                director_ids = []
                if director:
                    director_ids.append(director.id)
                    directors.append(
                        {
                            "id": director.id,
                            "email": director.email,
                            "full_name": (director.get_full_name() or "").strip() or director.email,
                        }
                    )
                class_directors.append(
                    {
                        "curricular_year": class_group.curricular_year,
                        "curricular_year_id": getattr(year, "id", None),
                        "label": getattr(year, "label", f"{class_group.curricular_year}.º ano"),
                        "class_group_id": class_group.id,
                        "class_group_code": class_group.code,
                        "class_group_label": class_group.label,
                        "director_ids": director_ids,
                        "directors": directors,
                        "status": getattr(active_assignment, "status", None),
                        "state": state,
                        "active_since": (
                            active_assignment.assigned_at.date().isoformat()
                            if active_assignment and active_assignment.assigned_at
                            else None
                        ),
                        "has_history": bool(history),
                        "requires_director_replacement": any(
                            item.requires_director_replacement for item in history
                        ) and not active_assignment,
                    }
                )
            items.append(
                {
                    "id": course.id,
                    "name": course.name,
                    "code": course.code,
                    "active": course.active,
                    "year_director_assignments": class_directors,
                    "curricular_years": [
                        {
                            "id": item.id,
                            "value": item.value,
                            "label": item.label,
                            "is_active": item.is_active,
                            "ordering": item.ordering,
                        }
                        for item in curricular_years
                    ],
                }
            )
        return items

    def get_supervisor_count(self, obj):
        return len(
            [item for item in self._memberships(obj) if item.role_in_group == OperationalGroupMembership.ROLE_SUPERVISOR]
        )

    def get_director_count(self, obj):
        return len([item for item in self._memberships(obj) if item.role_in_group == OperationalGroupMembership.ROLE_DIRECTOR])

    def get_course_count(self, obj):
        return len(self._group_courses(obj))


class OperationalGroupCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255)
    description = serializers.CharField(required=False, allow_blank=True)
    course_ids = serializers.ListField(child=serializers.IntegerField(), required=False)
    course_scopes = serializers.ListField(child=serializers.DictField(), required=False)
    course_year_directors = serializers.ListField(child=serializers.DictField(), required=False)
    course_assignments = serializers.ListField(child=serializers.DictField(), required=False)
    director_ids = serializers.ListField(child=serializers.IntegerField(), required=False)
    curricular_years = serializers.ListField(child=serializers.IntegerField(min_value=1), required=False)
    is_active = serializers.BooleanField(required=False, default=True)

    def validate_course_ids(self, value):
        course_ids = sorted(set(value or []))
        found = set(Course.objects.filter(id__in=course_ids).values_list("id", flat=True))
        missing = [course_id for course_id in course_ids if course_id not in found]
        if missing:
            raise serializers.ValidationError(f"Cursos inválidos: {', '.join(map(str, missing))}.")
        return course_ids

    def _validate_curricular_year_values(self, values):
        values = sorted(set(values or []))
        unsupported = [item for item in values if item not in SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES]
        if unsupported:
            raise serializers.ValidationError(
                f"Anos de escolaridade fora do âmbito SIGEE atual: {', '.join(map(str, unsupported))}."
            )
        found = set(
            CurricularYear.objects.filter(value__in=values, is_active=True).values_list("value", flat=True)
        )
        missing = [item for item in values if item not in found]
        if missing:
            raise serializers.ValidationError(
                f"Anos de escolaridade inválidos ou inativos: {', '.join(map(str, missing))}."
            )
        return values

    def validate_curricular_years(self, value):
        return self._validate_curricular_year_values(value)

    def validate_course_scopes(self, value):
        scopes = []
        course_ids = []
        for item in value or []:
            course_id = item.get("course_id") or item.get("id")
            if not isinstance(course_id, int):
                raise serializers.ValidationError("Cada âmbito de curso precisa de course_id inteiro.")
            curricular_years = item.get("curricular_years", [])
            if curricular_years is None:
                curricular_years = []
            if not isinstance(curricular_years, list):
                raise serializers.ValidationError("curricular_years deve ser uma lista.")
            scopes.append(
                {
                    "course_id": course_id,
                    "curricular_years": self._validate_curricular_year_values(curricular_years),
                }
            )
            course_ids.append(course_id)
        self.validate_course_ids(course_ids)
        return scopes

    def _validate_course_year_director_payload(self, value):
        rows = []
        course_ids = []
        director_ids = []
        seen = set()
        if not value:
            return rows
        for item in value:
            if "years" in item:
                course_id = item.get("course_id") or item.get("id")
                years = item.get("years") or []
                if not isinstance(years, list):
                    raise serializers.ValidationError("years deve ser uma lista.")
                for year_item in years:
                    rows.append(
                        {
                            "course_id": course_id,
                            "curricular_year": year_item.get("curricular_year") or year_item.get("value"),
                            "class_group_id": year_item.get("class_group_id"),
                            "class_group_code": year_item.get("class_group_code") or year_item.get("class_group"),
                            "director_ids": year_item.get("director_ids") or [],
                        }
                    )
            else:
                rows.append(
                    {
                        "course_id": item.get("course_id") or item.get("id"),
                        "curricular_year": item.get("curricular_year") or item.get("value"),
                        "class_group_id": item.get("class_group_id"),
                        "class_group_code": item.get("class_group_code") or item.get("class_group"),
                        "director_ids": item.get("director_ids") or [],
                    }
                )
        normalized = []
        for row in rows:
            course_id = row["course_id"]
            if not isinstance(course_id, int):
                raise serializers.ValidationError("Cada atribuição precisa de course_id inteiro.")
            try:
                curricular_year = int(row["curricular_year"])
            except (TypeError, ValueError):
                raise serializers.ValidationError("Cada atribuição precisa de ano de escolaridade válido.")
            raw_director_ids = row.get("director_ids") or []
            if not isinstance(raw_director_ids, list):
                raise serializers.ValidationError("director_ids deve ser uma lista.")
            try:
                clean_director_ids = sorted(set(int(item) for item in raw_director_ids))
            except (TypeError, ValueError):
                raise serializers.ValidationError("director_ids deve conter identificadores válidos.")
            if not clean_director_ids:
                raise serializers.ValidationError(
                    "Cada turma precisa de Diretor ativo. Use o fluxo de suspensão/substituição para alterar responsabilidades."
                )
            class_group_id = row.get("class_group_id")
            class_group_code = (row.get("class_group_code") or "").strip()
            if class_group_code:
                raise serializers.ValidationError("A turma deve ser selecionada por class_group_id existente, não escrita manualmente.")
            if class_group_id is None:
                raise serializers.ValidationError("Cada atribuição precisa de class_group_id.")
            if class_group_id is not None:
                try:
                    class_group_id = int(class_group_id)
                except (TypeError, ValueError):
                    raise serializers.ValidationError("class_group_id deve ser válido.")
                class_group = ClassGroup.objects.filter(id=class_group_id, is_active=True).first()
                if not class_group:
                    raise serializers.ValidationError("Turma inválida ou inativa.")
                if class_group.course_id != course_id or class_group.curricular_year != curricular_year:
                    raise serializers.ValidationError("Turma fora do curso ou ano de escolaridade.")
            key = (course_id, curricular_year, class_group_id, class_group_code)
            if key in seen:
                raise serializers.ValidationError("Existe uma atribuição duplicada para o mesmo curso, ano de escolaridade e turma.")
            seen.add(key)
            course_ids.append(course_id)
            director_ids.extend(clean_director_ids)
            normalized.append(
                {
                    "course_id": course_id,
                    "curricular_year": curricular_year,
                    "class_group_id": class_group_id,
                    "class_group_code": class_group_code,
                    "director_ids": clean_director_ids,
                }
            )
        self.validate_course_ids(course_ids)
        self._validate_curricular_year_values([item["curricular_year"] for item in normalized])
        self.validate_director_ids(director_ids)
        return normalized

    def validate_course_year_directors(self, value):
        return self._validate_course_year_director_payload(value)

    def validate_course_assignments(self, value):
        return self._validate_course_year_director_payload(value)

    def validate_director_ids(self, value):
        director_ids = sorted(set(value or []))
        found = set(DirectorProfile.objects.filter(user_id__in=director_ids).values_list("user_id", flat=True))
        missing = [director_id for director_id in director_ids if director_id not in found]
        if missing:
            raise serializers.ValidationError(f"Diretores inválidos: {', '.join(map(str, missing))}.")
        return director_ids

    def validate(self, attrs):
        if attrs.get("course_scopes") and attrs.get("course_ids"):
            raise serializers.ValidationError(
                {"course_scopes": "Use course_scopes ou course_ids, não ambos."}
            )
        if attrs.get("course_year_directors") and attrs.get("course_assignments"):
            raise serializers.ValidationError(
                {"course_year_directors": "Use course_year_directors ou course_assignments, não ambos."}
            )
        course_ids = set(attrs.get("course_ids") or [])
        course_ids.update(item.get("course_id") for item in attrs.get("course_scopes") or [] if item.get("course_id"))
        course_ids.update(item.get("course_id") for item in attrs.get("course_year_directors") or [] if item.get("course_id"))
        course_ids.update(item.get("course_id") for item in attrs.get("course_assignments") or [] if item.get("course_id"))
        if len(course_ids) != 1:
            raise serializers.ValidationError({"course_ids": "A área de coordenação deve ter exatamente um curso."})
        return attrs


class OperationalGroupUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255, required=False)
    description = serializers.CharField(required=False, allow_blank=True)
    is_active = serializers.BooleanField(required=False)
    course_ids = serializers.ListField(child=serializers.IntegerField(), required=False)

    validate_course_ids = OperationalGroupCreateSerializer.validate_course_ids

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError("Sem alterações para aplicar.")
        if "course_ids" in attrs and not attrs["course_ids"]:
            raise serializers.ValidationError({"course_ids": "Selecione pelo menos um curso associado."})
        return attrs


class OperationalGroupMembersSerializer(serializers.Serializer):
    director_ids = serializers.ListField(child=serializers.IntegerField(), required=True)

    def validate_director_ids(self, value):
        director_ids = sorted(set(value or []))
        found = set(DirectorProfile.objects.filter(user_id__in=director_ids).values_list("user_id", flat=True))
        missing = [director_id for director_id in director_ids if director_id not in found]
        if missing:
            raise serializers.ValidationError(f"Diretores inválidos: {', '.join(map(str, missing))}.")
        return director_ids


class OperationalGroupCoursesSerializer(serializers.Serializer):
    course_ids = serializers.ListField(child=serializers.IntegerField(), required=False)
    course_scopes = serializers.ListField(child=serializers.DictField(), required=False)
    course_year_directors = serializers.ListField(child=serializers.DictField(), required=False)
    course_assignments = serializers.ListField(child=serializers.DictField(), required=False)
    curricular_years = serializers.ListField(child=serializers.IntegerField(min_value=1), required=False)

    def validate_course_ids(self, value):
        course_ids = sorted(set(value or []))
        found = set(Course.objects.filter(id__in=course_ids).values_list("id", flat=True))
        missing = [course_id for course_id in course_ids if course_id not in found]
        if missing:
            raise serializers.ValidationError(f"Cursos inválidos: {', '.join(map(str, missing))}.")
        return course_ids

    def _validate_curricular_year_values(self, values):
        values = sorted(set(values or []))
        unsupported = [item for item in values if item not in SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES]
        if unsupported:
            raise serializers.ValidationError(
                f"Anos de escolaridade fora do âmbito SIGEE atual: {', '.join(map(str, unsupported))}."
            )
        found = set(
            CurricularYear.objects.filter(value__in=values, is_active=True).values_list("value", flat=True)
        )
        missing = [item for item in values if item not in found]
        if missing:
            raise serializers.ValidationError(
                f"Anos de escolaridade inválidos ou inativos: {', '.join(map(str, missing))}."
            )
        return values

    def validate_curricular_years(self, value):
        return self._validate_curricular_year_values(value)

    validate_director_ids = OperationalGroupCreateSerializer.validate_director_ids

    def validate_course_scopes(self, value):
        scopes = []
        course_ids = []
        for item in value or []:
            course_id = item.get("course_id") or item.get("id")
            if not isinstance(course_id, int):
                raise serializers.ValidationError("Cada âmbito de curso precisa de course_id inteiro.")
            curricular_years = item.get("curricular_years", [])
            if curricular_years is None:
                curricular_years = []
            if not isinstance(curricular_years, list):
                raise serializers.ValidationError("curricular_years deve ser uma lista.")
            scopes.append(
                {
                    "course_id": course_id,
                    "curricular_years": self._validate_curricular_year_values(curricular_years),
                }
            )
            course_ids.append(course_id)
        self.validate_course_ids(course_ids)
        return scopes

    _validate_course_year_director_payload = OperationalGroupCreateSerializer._validate_course_year_director_payload
    validate_course_year_directors = OperationalGroupCreateSerializer.validate_course_year_directors
    validate_course_assignments = OperationalGroupCreateSerializer.validate_course_assignments

    def validate(self, attrs):
        if not attrs.get("course_scopes") and "course_ids" not in attrs and not attrs.get("course_year_directors") and not attrs.get("course_assignments"):
            raise serializers.ValidationError({"course_ids": "Cursos são obrigatórios."})
        if attrs.get("course_scopes") and attrs.get("course_ids"):
            raise serializers.ValidationError(
                {"course_scopes": "Use course_scopes ou course_ids, não ambos."}
            )
        if attrs.get("course_year_directors") and attrs.get("course_assignments"):
            raise serializers.ValidationError(
                {"course_year_directors": "Use course_year_directors ou course_assignments, não ambos."}
            )
        course_ids = set(attrs.get("course_ids") or [])
        course_ids.update(item.get("course_id") for item in attrs.get("course_scopes") or [] if item.get("course_id"))
        course_ids.update(item.get("course_id") for item in attrs.get("course_year_directors") or [] if item.get("course_id"))
        course_ids.update(item.get("course_id") for item in attrs.get("course_assignments") or [] if item.get("course_id"))
        if len(course_ids) != 1:
            raise serializers.ValidationError({"course_ids": "A área de coordenação deve ter exatamente um curso."})
        return attrs
