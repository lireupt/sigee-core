import csv
import io
from datetime import datetime, time
from io import StringIO

CSV_UPLOAD_MAX_BYTES = 2 * 1024 * 1024  # 2 MB
CSV_UPLOAD_MAX_ROWS = 1000
from rest_framework.decorators import action
from rest_framework.generics import CreateAPIView, UpdateAPIView, ListAPIView, ListCreateAPIView, RetrieveUpdateAPIView, RetrieveUpdateDestroyAPIView
from rest_framework.views import APIView
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.response import Response
from rest_framework import status, viewsets
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.permissions import IsAuthenticated, AllowAny
import logging
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.http import Http404
from django.http import HttpResponse
from typing import Optional
from rest_framework import serializers
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from django.core.exceptions import ValidationError as DjangoValidationError

from users.serializers import (  # noqa: F401
    InvitationSerializer,
    CompanyProfileValidationSerializer,
    PreferredStaffContextSerializer,
    StudentDetailSerializer,
    StudentAdministrativeUpdateSerializer,
    StudentListSerializer,
    CourseSerializer,
    DirectorSummarySerializer,
    OperationalGroupCoursesSerializer,
    OperationalGroupCreateSerializer,
    OperationalGroupMembersSerializer,
    OperationalGroupSerializer,
    OperationalGroupUpdateSerializer,
    ClassGroupSerializer,
    TurmaSerializer,
    TurmaOccurrenceSerializer,
    StudentEnrollmentRenewalSerializer,
    StudentEnrollmentSerializer,
    StudentEnrollmentWriteSerializer,
    DomainEventSerializer,
    InstitutionProfileSerializer,
    NotificationSerializer,
)
from users.permissions import (
    IsDirectorOrAdmin,
    IsDirectorOrSuperDirector,
    IsSuperDirector,
    CanManagePlatformAdmins,
)
from core import policies as policy
from core.policies import roles as policy_roles
from core import audit as domain_audit
from core.institution.auth import email_domain
from core.institution.config import get_school_email_domain, get_student_email_example
from users.utils.course_scopes import (
    filter_queryset_by_course_scope_entries,
    get_course_scope_entries_for_context,
    get_director_course_ids,
    get_super_director_director_user_ids,
    get_technician_course_ids,
)
from users import policies as user_policies
from users.auth_views import set_auth_cookies
from users.auth_utils import (
    update_user_role,
    require_valid_invitation,
    accept_invitation,
    get_active_invitation_for_email,
    require_xsrf_token,
)
from users.throttles import (
    GoogleLoginThrottle,
    InvitationSessionThrottle,
    CompanyInviteAcceptThrottle,
    InvitationValidateThrottle,
)
from users.utils.invite_tokens import validate_invite_token, validate_company_invite_acceptance
from users.utils.school_years import (
    ActiveSchoolYearResolutionError,
    apply_school_year_scope,
    get_active_school_year,
    get_effective_school_year,
    resolve_effective_school_year,
)
from users.services.company_course_scopes import filter_companies_by_course_scope, filter_companies_for_director_visibility
from users.services.company_preferences import normalize_requested_course_ids, validate_requested_course_ids
from users.services.acting_context import DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT, get_request_acting_context
from users.services.director_state import resolve_director_operational_state
from users.services.identity_payload import build_me_identity_metadata
from users.services.email_identity import email_conflict, get_unique_user_by_email
from users.services.institutional_policy import (
    is_allowed_auth_domain,
    is_allowed_school_email,
    matches_student_email,
)
from users.services.provisioning import (
    assign_director_courses_from_legacy_invitation,
    assign_director_courses_from_v2_invite,
    create_google_user_from_claims,
    ensure_director_identity,
    ensure_director_profile,
    ensure_invited_student_profile,
    update_existing_google_user_from_claims,
    update_google_staff_user_from_claims,
)
from internships.services.progress_metrics import assignment_progress_annotation_expressions
from internships.serializers import FinalEvaluationPolicySerializer, FinalEvaluationPolicyWriteSerializer
from internships.models import AssignmentDocument, CandidateApplication, GeneratedAssignmentDocument, Internship, InternshipAssignment, InternshipPlacement
from internships.services.daily_summary_reports import _format_pdf_datetime, _render_simple_pdf
from internships.services.progress_metrics import assignment_progress_snapshot
from internships.services.final_evaluation_policies import (
    deactivate_final_evaluation_policy,
    get_active_final_evaluation_policy,
    upsert_final_evaluation_policy,
)

from users.utils.send_invitation_email import send_invitation_email
from users.utils.invitation_roles import (
    normalize_email_for_target_role,
    normalize_target_role,
    role_from_target,
    validate_email_for_target_role,
    validate_legacy_email_for_target_role,
)
from core.pagination import DefaultPagination
from users.models import (
    Invitation,
    InvitationCourse,
    CompanyAccessActivationToken,
    CompanyProfile,
    CompanyCourse,
    StudentInvitationData,
    StudentProfile,
    ClassGroup,
    DirectorProfile,
    DirectorCourse,
    StudentEnrollment,
    StudentEnrollmentTransitionDecision,
    StudentDetails,
    SchoolYear,
    CurricularYear,
    Course,
    DomainEvent,
    InstitutionProfile,
    Notification,
    Invite,
    InviteCourse,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupCourseDirectorAssignment,
    OperationalGroupMembership,
    SchoolResponsibility,
    SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES,
    Turma,
)

from django.contrib.auth import get_user_model
User = get_user_model()
from django.db.models import Q, Exists, OuterRef, Prefetch, Count, Sum, Subquery


def _ensure_director_identity(user):
    return ensure_director_identity(user)


def _company_legacy_invites_enabled() -> bool:
    return bool(
        getattr(settings, "LEGACY_COMPANY_INVITES_ENABLED", False)
        or getattr(settings, "LEGACY_INVITES_ENABLED", False)
    )
from django.db.models.functions import Coalesce
from django.utils.dateparse import parse_date, parse_datetime

from django.utils import timezone
from django.conf import settings

from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt

from rest_framework_simplejwt.tokens import RefreshToken
from django.contrib.auth.models import update_last_login
from users.auth_providers import AuthCredentials, get_auth_provider
from users.utils.student_identifiers import extract_process_number, normalize_student_display_name, STUDENT_EMAIL_RE
from users.utils.login_events import record_login_event
from users.utils.logging import maybe_add_token_prefix
from users.utils.request_meta import get_client_ip, get_user_agent
import uuid

import re

logger = logging.getLogger(__name__)


def _blocking_assignment_statuses():
    from internships.models import InternshipAssignment

    return [
        InternshipAssignment.STATUS_PROPOSED,
        InternshipAssignment.STATUS_ACCEPTED,
    ]


def _duplicate_email_response(email: str):
    return Response(
        {
            "detail": "Existem múltiplas contas com este email. É necessária revisão manual antes de continuar.",
            "code": "duplicate_email_manual_review_required",
            "email": _mask_email(email),
        },
        status=status.HTTP_409_CONFLICT,
    )


from core.utils.csv_export import (  # noqa: E402
    csv_response as _csv_response,
    is_csv_export as _is_csv_export,
)


class DisableThrottlingMixin:
    def get_throttles(self):
        if getattr(settings, "DISABLE_THROTTLING", False):
            return []
        return super().get_throttles()


def _mask_email(email: str) -> str:
    if not email or "@" not in email:
        return email or ""
    local, domain = email.split("@", 1)
    if not local:
        return f"***@{domain}"
    return f"{local[0]}***@{domain}"


def _revoke_active_invites(email: str, role: str):
    """
    Revoga convites ativos (não aceites, não revogados, não expirados) para o mesmo email+role.
    Regra A: apenas um convite ativo por email/role.
    """
    now = timezone.now()
    Invitation.objects.filter(
        email__iexact=email,
        role=role,
        accepted=False,
        revoked_at__isnull=True,
    ).filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=now)
    ).update(revoked_at=now)


def _is_allowed_domain(email: str, hd_claim: Optional[str]) -> bool:
    """Enforce configured school domain, optionally matching Google's hd claim."""
    if not email or "@" not in email:
        return False
    domain = email_domain(email)
    if not is_allowed_auth_domain(email):
        return False
    if hd_claim and hd_claim.lower() != domain:
        return False
    return True


class CompanyInviteAcceptSerializer(serializers.Serializer):
    nif = serializers.CharField(max_length=9)
    nome_empresa = serializers.CharField(max_length=255, required=False, allow_blank=True)
    legal_name = serializers.CharField(max_length=255, required=False, allow_blank=True)
    company_email = serializers.EmailField(required=False, allow_blank=True)
    contact_name = serializers.CharField(max_length=255, required=False, allow_blank=True)
    contact_email = serializers.EmailField(required=False, allow_blank=True)
    requested_course_ids = serializers.ListField(child=serializers.IntegerField(), required=False, allow_empty=True)
    requested_areas = serializers.CharField(required=False, allow_blank=True)

    def validate_nif(self, value):
        if not (value.isdigit() and len(value) == 9):
            raise serializers.ValidationError("NIF deve ter 9 dígitos.")
        if CompanyProfile.objects.filter(nif=value).exists():
            raise serializers.ValidationError(
                "O NIF já existe associado a outra conta. Insira um NIF diferente ou contacte o Diretor de Curso."
            )
        return value

    def validate_requested_course_ids(self, value):
        try:
            return validate_requested_course_ids(normalize_requested_course_ids(value))
        except ValueError:
            raise serializers.ValidationError("Selecione apenas cursos válidos.")

class InvitationCreateView(ListCreateAPIView):
    queryset = Invitation.objects.all()
    serializer_class = InvitationSerializer
    permission_classes = [IsDirectorOrSuperDirector]
    pagination_class = DefaultPagination

    def get_permissions(self):
        return [IsDirectorOrSuperDirector()]

    def get_queryset(self):
        qs = Invitation.objects.all().select_related("created_by").order_by("-created_at")
        user = self.request.user
        acting_context = get_request_acting_context(self.request, user)
        now = timezone.now()
        if policy.can_view_all_courses(user):
            pass
        elif acting_context == SUPER_DIRECTOR_CONTEXT:
            course_ids = policy.director_course_ids(user, request=self.request)
            qs = qs.filter(Q(created_by=user) | Q(invitation_courses__course_id__in=course_ids or set())).distinct()
        else:
            qs = qs.filter(created_by=user)
        target_role = (self.request.query_params.get("target_role") or "").strip().lower()
        if target_role:
            qs = qs.filter(Q(target_role=target_role) | Q(role=role_from_target(target_role)))
        email = (self.request.query_params.get("email") or "").strip().lower()
        if email:
            qs = qs.filter(email__icontains=email)
        status_param = (self.request.query_params.get("status") or "").strip().lower()
        if status_param == "pending":
            qs = qs.filter(accepted=False, revoked_at__isnull=True).filter(
                Q(expires_at__isnull=True) | Q(expires_at__gt=now)
            )
        elif status_param == "accepted":
            qs = qs.filter(accepted=True)
        elif status_param == "revoked":
            qs = qs.filter(accepted=False, revoked_at__isnull=False).filter(
                Q(expires_at__isnull=True) | Q(expires_at__gt=now)
            )
        elif status_param == "expired":
            qs = qs.filter(accepted=False, expires_at__lte=now)
        return qs

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)

    def create(self, request, *args, **kwargs):
        email = request.data.get("email", "").strip().lower()
        role = request.data.get("role")
        target_role = request.data.get("target_role")
        normalized_target = normalize_target_role(role, target_role)

        logger.warning(
            "legacy_invitation_create_attempt",
            extra={
                "event": "legacy_invitation_create_attempt",
                "email": _mask_email(email),
                "target_role": normalized_target,
                "created_by": request.user.id if request.user and request.user.is_authenticated else None,
            },
        )

        if normalized_target == "student":
            return Response(
                {
                    "detail": "Sistema de convites antigo desativado. Utilize o V2.",
                    "code": "legacy_invite_disabled",
                },
                status=status.HTTP_410_GONE,
            )

        if not getattr(settings, "LEGACY_INVITES_ENABLED", False) or not (request.user and request.user.is_staff):
            return Response(
                {
                    "detail": "Sistema de convites antigo desativado. Utilize o V2.",
                    "code": "legacy_invite_disabled",
                },
                status=status.HTTP_410_GONE,
            )

        if not normalized_target:
            raise ValidationError({"role": "Role é obrigatório."})

        if normalized_target in {"course_director", "super_director", "staff_technician"}:
            if not policy.can_invite_directors(request.user):
                return Response(
                    {"detail": "Não tem permissões para convidar este tipo de utilizador.", "code": "not_allowed_for_role"},
                    status=status.HTTP_403_FORBIDDEN,
                )
        elif normalized_target in {"student", "company"}:
            if not policy.can_invite_companies(request.user):
                return Response(
                    {"detail": "Não tem permissões para convidar este tipo de utilizador.", "code": "not_allowed_for_role"},
                    status=status.HTTP_403_FORBIDDEN,
                )

        valid_email, error_code, message = validate_legacy_email_for_target_role(email, normalized_target)
        if not valid_email:
            return Response(
                {"detail": message, "code": error_code or "invalid_email_pattern_for_role"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if email and User.objects.filter(email__iexact=email).exists():
            return Response(
                {
                    "detail": "Já existe uma conta com este email. Utilize o login ou contacte o Diretor de Curso.",
                    "code": "email_already_exists",
                },
                status=status.HTTP_409_CONFLICT,
            )
        if email and normalized_target:
            active_role = Invitation._map_target_to_role(normalized_target)
            if get_active_invitation_for_email(email, [active_role]):
                return Response(
                    {"detail": "Já existe um convite ativo para este email.", "code": "email_already_invited"},
                    status=status.HTTP_409_CONFLICT,
                )
        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        email = serializer.validated_data.get("email")
        user = self.request.user
        courses = serializer.validated_data.pop("courses", []) if hasattr(serializer, "validated_data") else []
        valid_courses = Course.objects.none()
        if courses:
            valid_courses = Course.objects.filter(id__in=courses)
            found_ids = set(valid_courses.values_list("id", flat=True))
            missing = [cid for cid in courses if cid not in found_ids]
            if missing:
                raise ValidationError({"courses": "Cursos inválidos."})

        invitation = serializer.save(created_by=user)

        if courses:
            InvitationCourse.objects.filter(invitation=invitation).delete()
            InvitationCourse.objects.bulk_create(
                [InvitationCourse(invitation=invitation, course=course) for course in valid_courses]
            )
        extra = {
            "event": "invitation_created",
            "email": _mask_email(invitation.email),
            "role": invitation.target_role or invitation.role,
            "created_by": user.id if user else None,
            "expires_at": invitation.expires_at.isoformat() if invitation.expires_at else None,
        }
        logger.info("invitation_created", extra=maybe_add_token_prefix(extra, invitation.token))
        send_invitation_email(invitation.email, invitation.token, invitation.target_role or invitation.role)


class InvitationCSVUploadView(APIView):
    """Permite upload de CSV para criar múltiplos convites de alunos."""

    parser_classes = [MultiPartParser, FormParser]
    permission_classes = [IsDirectorOrAdmin]

    def post(self, request, format=None):
        logger.warning(
            "legacy_invitation_create_attempt",
            extra={
                "event": "legacy_invitation_create_attempt",
                "target_role": "student",
                "created_by": request.user.id if request.user and request.user.is_authenticated else None,
            },
        )
        if not getattr(settings, "LEGACY_INVITES_ENABLED", False) or not (request.user and request.user.is_staff):
            return Response(
                {"detail": "Sistema de convites antigo desativado. Utilize o V2.", "code": "legacy_invite_disabled"},
                status=status.HTTP_410_GONE,
            )
        file = request.FILES.get("file")
        if not file:
            return Response({"detail": "Ficheiro não enviado."}, status=400)

        if getattr(file, "size", 0) > CSV_UPLOAD_MAX_BYTES:
            return Response(
                {"detail": "Ficheiro CSV excede o limite de 2 MB."},
                status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            )

        text_stream = io.TextIOWrapper(file, encoding="utf-8", newline="")
        reader = csv.DictReader(text_stream)

        expected_fields = {"email", "nome_completo", "processo", "nif"}
        if set(reader.fieldnames or []) != expected_fields:
            return Response({"detail": "Cabeçalho do CSV inválido"}, status=400)

        created = 0
        errors = []

        for i, row in enumerate(reader, start=2):  # linha 2 pois linha 1 é header
            if i - 1 > CSV_UPLOAD_MAX_ROWS:
                errors.append(
                    {"linha": i, "email": "", "erro": "Limite de 1000 linhas excedido."}
                )
                break
            email = row.get("email", "").strip().lower()
            full_name = row.get("nome_completo", "").strip()
            student_number = row.get("processo", "").strip()
            nif = row.get("nif", "").strip()

            # Validações
            if not (email and full_name and student_number and nif):
                errors.append({"linha": i, "email": email, "erro": "Campos obrigatórios em falta."})
                continue

            if not STUDENT_EMAIL_RE.match(email):
                errors.append({"linha": i, "email": email, "erro": f"Email inválido. Use o formato {get_student_email_example()}."})
                continue

            if not (nif.isdigit() and len(nif) == 9):
                errors.append({"linha": i, "email": email, "erro": "NIF deve ter 9 dígitos."})
                continue

            if not student_number.isdigit():
                errors.append({"linha": i, "email": email, "erro": "Número de processo deve conter apenas dígitos."})
                continue

            if User.objects.filter(email__iexact=email).exists():
                errors.append(
                    {"linha": i, "email": email, "erro": "Já existe uma conta com este email. Utilize o login ou contacte o Diretor de Curso."}
                )
                continue

            if get_active_invitation_for_email(email, ["student"]):
                errors.append({"linha": i, "email": email, "erro": "Já existe um convite ativo para este email."})
                continue

            if Invitation.objects.filter(email=email).exists():
                _revoke_active_invites(email=email, role="student")

            try:
                invitation = Invitation.objects.create(
                    email=email,
                    role="student",
                    target_role="student",
                    created_by=request.user if request.user and request.user.is_authenticated else None,
                )
                StudentInvitationData.objects.create(
                    invitation=invitation,
                    full_name=full_name,
                    student_number=student_number,
                    nif=nif
                )
                send_invitation_email(email, invitation.token, "student")
                created += 1
            except Exception as e:
                errors.append({"linha": i, "email": email, "erro": str(e)})

        return Response({"created": created, "errors": errors})


class InvitationResendView(APIView):
    permission_classes = [IsAuthenticated, IsDirectorOrSuperDirector]

    def post(self, request, pk, format=None):
        logger.warning(
            "legacy_invitation_create_attempt",
            extra={
                "event": "legacy_invitation_create_attempt",
                "target_role": "resend",
                "created_by": request.user.id if request.user and request.user.is_authenticated else None,
            },
        )
        try:
            invitation = Invitation.objects.get(pk=pk)
        except Invitation.DoesNotExist:
            return Response({"detail": "Convite não encontrado."}, status=status.HTTP_404_NOT_FOUND)

        is_company_invite = (invitation.target_role or invitation.role) == "company"
        if is_company_invite:
            if not _company_legacy_invites_enabled():
                return Response(
                    {
                        "detail": "Os convites diretos a empresas não estão disponíveis neste momento.",
                        "code": "company_invites_disabled",
                    },
                    status=status.HTTP_410_GONE,
                )
        elif not getattr(settings, "LEGACY_INVITES_ENABLED", False):
            return Response(
                {"detail": "Sistema de convites antigo desativado. Utilize o V2.", "code": "legacy_invite_disabled"},
                status=status.HTTP_410_GONE,
            )

        if request.user.is_staff:
            pass
        elif get_request_acting_context(request, request.user) == SUPER_DIRECTOR_CONTEXT and is_company_invite:
            pass
        else:
            if invitation.created_by_id != request.user.id:
                return Response({"detail": "Sem permissões para este convite."}, status=status.HTTP_403_FORBIDDEN)
            if invitation.target_role in {"course_director", "super_director", "staff_technician"}:
                return Response({"detail": "Sem permissões para este convite."}, status=status.HTTP_403_FORBIDDEN)

        if invitation.accepted:
            return Response({"detail": "Convite já foi aceite. Crie um novo convite."}, status=status.HTTP_400_BAD_REQUEST)

        # Revoga o convite antigo
        invitation.revoked_at = timezone.now()
        invitation.save(update_fields=["revoked_at"])

        # Cria novo convite com novo token/expiração
        new_invitation = Invitation.objects.create(
            email=invitation.email,
            role=invitation.role,
            target_role=invitation.target_role,
            created_by=request.user if request.user and request.user.is_authenticated else None,
        )

        # Replica dados do aluno, se existirem
        data = getattr(invitation, "student_invitation_data", None)
        if data:
            StudentInvitationData.objects.create(
                invitation=new_invitation,
                full_name=data.full_name,
                student_number=data.student_number,
                nif=data.nif,
            )

        send_invitation_email(new_invitation.email, new_invitation.token, new_invitation.target_role or new_invitation.role)

        return Response(
            {
                "detail": "Convite reenviado.",
                "token": str(new_invitation.token),
                "expires_at": new_invitation.expires_at,
            },
            status=status.HTTP_201_CREATED,
        )

class InvitationPreviewUploadView(APIView):
    """
    Pré-visualização dos dados do CSV antes da submissão dos convites.
    Não cria nenhum registo na base de dados.
    """
    parser_classes = [MultiPartParser, FormParser]
    permission_classes = [IsAuthenticated, IsDirectorOrAdmin]

    def post(self, request, format=None):
        file = request.FILES.get("file")
        if not file:
            return Response({"detail": "Ficheiro não enviado."}, status=400)

        if getattr(file, "size", 0) > CSV_UPLOAD_MAX_BYTES:
            return Response(
                {"detail": "Ficheiro CSV excede o limite de 2 MB."},
                status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            )

        text_stream = io.TextIOWrapper(file, encoding="utf-8", newline="")
        reader = csv.DictReader(text_stream)

        # Verifica se o cabeçalho está correto
        expected_fields = {"email", "nome_completo", "processo", "nif"}
        if set(reader.fieldnames or []) != expected_fields:
            return Response({"detail": "Cabeçalho do CSV inválido."}, status=400)

        valid = []
        errors = []

        for i, row in enumerate(reader, start=2):
            if i - 1 > CSV_UPLOAD_MAX_ROWS:
                errors.append(
                    {"linha": i, "email": "", "erro": "Limite de 1000 linhas excedido."}
                )
                break
            email = row.get("email", "").strip().lower()
            full_name = row.get("nome_completo", "").strip()
            student_number = row.get("processo", "").strip()
            nif = row.get("nif", "").strip()

            if not (email and full_name and student_number and nif):
                errors.append({"linha": i, "email": email, "erro": "Campos obrigatórios em falta."})
                continue

            if not STUDENT_EMAIL_RE.match(email):
                errors.append({"linha": i, "email": email, "erro": f"Email inválido. Use o formato {get_student_email_example()}."})
                continue

            if not (nif.isdigit() and len(nif) == 9):
                errors.append({"linha": i, "email": email, "erro": "NIF deve ter 9 dígitos."})
                continue

            if not student_number.isdigit():
                errors.append({"linha": i, "email": email, "erro": "Número de processo deve conter apenas dígitos."})
                continue

            valid.append({
                "linha": i,
                "email": email,
                "nome_completo": full_name,
                "processo": student_number,
                "nif": nif
            })

        return Response({"valid": valid, "errors": errors})
    
    
class InvitationValidateView(APIView):
    """Validate an invitation token before redirecting to Google login."""

    authentication_classes = []
    permission_classes = []
    throttle_classes = [InvitationValidateThrottle]

    def get(self, request, token, format=None):
        try:
            token_hash = Invitation.hash_token(token)
            invitation = Invitation.objects.get(token_hash=token_hash)
        except Invitation.DoesNotExist:
            return Response({"detail": "Invalid token."}, status=status.HTTP_404_NOT_FOUND)

        now = timezone.now()
        if invitation.accepted:
            return Response({"detail": "Convite já utilizado."}, status=status.HTTP_410_GONE)
        if invitation.revoked_at or (invitation.expires_at and invitation.expires_at <= now):
            extra = {
                "event": "invitation_expired",
                "email": _mask_email(invitation.email),
                "status": "used_or_expired",
            }
            logger.info("invitation_expired", extra=maybe_add_token_prefix(extra, invitation.token))
            return Response({"detail": "Convite expirado."}, status=status.HTTP_410_GONE)

        data = {
            "email": invitation.email,
            "role": invitation.role,
            "target_role": invitation.target_role or Invitation._map_role_to_target(invitation.role),
        }
        return Response(data)

    
class CompanyProfileValidationView(UpdateAPIView):
    queryset = CompanyProfile.objects.all()
    serializer_class = CompanyProfileValidationSerializer
    permission_classes = [IsAuthenticated, IsDirectorOrSuperDirector]
    lookup_field = "pk"

    def get_queryset(self):
        qs = CompanyProfile.objects.all()
        user = self.request.user
        acting_context = get_request_acting_context(self.request, user)
        effective_year = None
        try:
            effective_year = get_effective_school_year(self.request)
        except ValidationError:
            effective_year = None
        if user.is_staff:
            return qs
        if acting_context == SUPER_DIRECTOR_CONTEXT:
            return qs
        if acting_context == DIRECTOR_CONTEXT:
            course_ids = policy.director_course_ids(
                user,
                school_year=effective_year.code if effective_year else None,
                request=self.request,
            )
            if not course_ids:
                return qs.none()
            return filter_companies_for_director_visibility(
                qs,
                course_ids=course_ids,
                school_year=effective_year,
            )
        return qs.none()

    def update(self, request, *args, **kwargs):
        if not request.user.is_staff and get_request_acting_context(request, request.user) != SUPER_DIRECTOR_CONTEXT:
            raise PermissionDenied("Apenas o Super Diretor pode validar contas de empresa.")
        return super().update(request, *args, **kwargs)

    def perform_update(self, serializer):
        profile = self.get_object()
        previous_status = profile.status
        instance = serializer.save()
        if previous_status != instance.status:
            from users.utils.notifications import (
                COMPANY_APPROVED_ACCOUNT,
                COMPANY_REJECTED_ACCOUNT,
                dispatch_notification,
            )
            if instance.status == CompanyProfile.STATUS_APPROVED:
                dispatch_notification(COMPANY_APPROVED_ACCOUNT, instance, actor=self.request.user)
            if instance.status == CompanyProfile.STATUS_REJECTED:
                dispatch_notification(COMPANY_REJECTED_ACCOUNT, instance, actor=self.request.user)
            domain_audit.log(
                "company_validated",
                actor=self.request.user,
                entity=instance,
                metadata={
                    "company_profile_id": instance.id,
                    "company_name": instance.nome_empresa or instance.legal_name or "",
                    "from_status": previous_status,
                    "to_status": instance.status,
                    "actor_role": getattr(self.request.user, "role", ""),
                },
            )

class InvitationSessionStoreView(APIView):
    authentication_classes = []
    permission_classes = []
    throttle_classes = [InvitationSessionThrottle]

    def post(self, request, token, format=None):
        try:
            require_xsrf_token(request)
        except PermissionDenied as exc:
            logger.info(
                "invitation_session_store_failed",
                extra={
                    "event": "invitation_session_store_failed",
                    "reason": "XSRF_MISSING",
                },
            )
            raise exc

        invitation = validate_invite_token(token)
        request.session.cycle_key()
        request.session["invitation_token"] = str(invitation.token)
        logger.info(
            "invitation_session_store",
            extra={
                "event": "invitation_session_store",
                "session_key": getattr(request.session, "session_key", None),
                "invitation_id": invitation.id,
                "email": _mask_email(invitation.email),
                "role": invitation.target_role or invitation.role,
            },
        )
        return Response(
            {"detail": "Token de convite armazenado na sessão com sucesso."}
        )


class CompanyInviteAcceptView(APIView):
    """
    Accepts a company invitation using the invitation_token stored in session.
    Creates/links a User(role=company) and CompanyProfile, marks invite accepted, returns JWT.
    """

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [CompanyInviteAcceptThrottle]

    def post(self, request, format=None):
        try:
            require_xsrf_token(request)
        except PermissionDenied as exc:
            logger.info(
                "company_invite_accept_failed",
                extra={
                    "event": "company_invite_accept",
                    "reason_code": "XSRF_MISSING",
                },
            )
            raise exc

        invitation_token = request.session.get("invitation_token")
        if not invitation_token:
            logger.info(
                "company_invite_accept_failed",
                extra={
                    "event": "company_invite_accept",
                    "reason_code": "INVITATION_TOKEN_MISSING",
                },
            )
            raise PermissionDenied("Convite obrigatório.")

        serializer = CompanyInviteAcceptSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        nif = serializer.validated_data["nif"]
        nome_empresa = serializer.validated_data.get("nome_empresa", "")
        legal_name = serializer.validated_data.get("legal_name") or nome_empresa
        company_email = serializer.validated_data.get("company_email") or (request.data.get("company_email") or "")
        contact_name = serializer.validated_data.get("contact_name") or ""
        contact_email = serializer.validated_data.get("contact_email") or ""
        requested_course_ids = serializer.validated_data.get("requested_course_ids") or []
        requested_areas = (serializer.validated_data.get("requested_areas") or "").strip()

        user_cache = {}
        invitation = validate_company_invite_acceptance(
            invitation_token,
            company_email,
            user_lookup=lambda email: user_cache.setdefault(
                "user", get_unique_user_by_email(email)
            ),
        )
        email_conflict_state = email_conflict(invitation.email if invitation else company_email)
        if email_conflict_state:
            return _duplicate_email_response(email_conflict_state.email)
        missing = {}
        if not legal_name:
            missing["legal_name"] = "Campo obrigatório."
        if not company_email:
            missing["company_email"] = "Campo obrigatório."
        if not contact_name:
            missing["contact_name"] = "Campo obrigatório."
        if not contact_email:
            missing["contact_email"] = "Campo obrigatório."
        if missing:
            raise ValidationError(missing)

        with transaction.atomic():
            email = invitation.email.lower().strip()

            user = user_cache.get("user")

            if not user and CompanyProfile.objects.filter(nif=nif).exists():
                return Response(
                    {
                        "detail": "O NIF já existe associado a outra conta. Insira um NIF diferente ou contacte o Diretor de Curso."
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if not user:
                user = User.objects.create_user(
                    username=email.split("@")[0],
                    email=email,
                    role="company",
                    password=None,
                )

            if CompanyProfile.objects.filter(nif=nif).exclude(user=user).exists():
                return Response(
                    {
                        "detail": "O NIF já existe associado a outra conta. Insira um NIF diferente ou contacte o Diretor de Curso."
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Cria CompanyProfile se não existir
            if not hasattr(user, "company_profile"):
                try:
                    CompanyProfile.objects.create(
                        user=user,
                        nif=nif,
                        nome_empresa=nome_empresa,
                        name=nome_empresa,
                        legal_name=legal_name,
                        email=company_email or user.email,
                        company_email=company_email or user.email,
                        contact_name=contact_name,
                        contact_email=contact_email,
                    )
                except IntegrityError:
                    return Response(
                        {
                            "detail": "O NIF já existe associado a outra conta. Insira um NIF diferente ou contacte o Diretor de Curso."
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )

            profile = getattr(user, "company_profile", None)
            if profile:
                invite_course_ids = list(
                    InvitationCourse.objects.filter(invitation=invitation).values_list("course_id", flat=True)
                )
                if not requested_course_ids and invite_course_ids:
                    requested_course_ids = invite_course_ids
                profile.requested_course_ids = requested_course_ids
                profile.requested_areas = requested_areas
                profile.save(update_fields=["requested_course_ids", "requested_areas", "updated_at"])

            invitation.accepted = True
            invitation.save(update_fields=["accepted"])
            domain_audit.log(
                "invite_accepted",
                actor=user,
                entity=invitation,
                metadata={
                    "invite_id": invitation.id,
                    "invite_type": invitation.role,
                    "invited_email": invitation.email,
                    "resulting_role": getattr(user, "role", None),
                    "target_role": invitation.target_role or invitation.role,
                },
            )

            # remove token da sessão
            request.session.cycle_key()
            request.session.pop("invitation_token", None)

        refresh = RefreshToken.for_user(user)
        refresh['original_iat'] = int(timezone.now().timestamp())
        access = refresh.access_token

        logger.info(
            "invitation_accepted",
            extra={
                "event": "invitation_accepted",
                "email": _mask_email(invitation.email),
                "user_id": user.id,
                "role": getattr(user, "role", None),
            },
        )
        logger.warning(
            "legacy_invitation_accepted",
            extra={
                "event": "legacy_invitation_accepted",
                "invitation_id": invitation.id,
                "email": _mask_email(invitation.email),
                "role": invitation.target_role or invitation.role,
            },
        )

        return Response(
            {
                "refresh": str(refresh),
                "access": str(access),
                "user": {
                    "id": user.id,
                    "email": user.email,
                    "role": getattr(user, "role", None),
                },
            }
        )


class CompanyAccessActivationView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def _get_token(self, raw_token):
        token_hash = CompanyAccessActivationToken.hash_token(raw_token)
        activation = (
            CompanyAccessActivationToken.objects.select_related("company", "company__user")
            .filter(token_hash=token_hash)
            .first()
        )
        if not activation or activation.used_at is not None or activation.is_expired():
            raise NotFound("Link de ativação inválido ou expirado.")
        company = activation.company
        if company.user_id or company.access_status == CompanyProfile.ACCESS_ACTIVE_WITH_ACCOUNT:
            raise ValidationError({"detail": "A empresa já tem uma conta ativa."})
        if company.access_status == CompanyProfile.ACCESS_DISABLED:
            raise ValidationError({"detail": "O acesso desta empresa está desativado."})
        return activation

    def get(self, request, token):
        activation = self._get_token(token)
        company = activation.company
        return Response(
            {
                "company_name": company.legal_name or company.trade_name or company.nome_empresa,
                "email": company.company_email,
                "expires_at": activation.expires_at,
            }
        )

    def post(self, request, token):
        activation = self._get_token(token)
        password = str(request.data.get("password") or "")
        password_confirm = str(request.data.get("password_confirm") or request.data.get("passwordConfirm") or "")
        if len(password) < 8:
            raise ValidationError({"password": "A password deve ter pelo menos 8 caracteres."})
        if password != password_confirm:
            raise ValidationError({"password_confirm": "As passwords não coincidem."})

        email = (activation.company.company_email or activation.company.contact_email or "").strip().lower()
        if not email:
            raise ValidationError({"detail": "A empresa não tem email definido para ativação."})
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError({"detail": "Já existe uma conta com este email. Contacte a escola."})

        with transaction.atomic():
            locked = (
                CompanyAccessActivationToken.objects.select_for_update()
                .select_related("company")
                .get(pk=activation.pk)
            )
            if locked.used_at is not None or locked.is_expired():
                raise NotFound("Link de ativação inválido ou expirado.")
            company = CompanyProfile.objects.select_for_update().get(pk=locked.company_id)
            if company.user_id:
                raise ValidationError({"detail": "A empresa já tem uma conta ativa."})

            username_base = (email.split("@", 1)[0] or "company")[:24]
            username = username_base
            counter = 1
            while User.objects.filter(username=username).exists():
                counter += 1
                username = f"{username_base}{counter}"[:30]
            user = User.objects.create_user(
                username=username,
                email=email,
                role="company",
                password=password,
                first_name=company.contact_name or company.legal_name,
            )
            company.user = user
            company.access_status = CompanyProfile.ACCESS_ACTIVE_WITH_ACCOUNT
            company.access_activated_at = timezone.now()
            company.activation_status = CompanyProfile.ACTIVATION_ACTIVE
            company.status = CompanyProfile.STATUS_APPROVED
            company.save(
                update_fields=[
                    "user",
                    "access_status",
                    "access_activated_at",
                    "activation_status",
                    "status",
                    "profile_completed",
                    "updated_at",
                ]
            )
            locked.used_at = timezone.now()
            locked.save(update_fields=["used_at"])
            domain_audit.log(
                "company_profile_claimed",
                actor=user,
                entity=company,
                metadata={
                    "company_uuid": str(company.uuid),
                    "activation_token_id": locked.id,
                },
            )

        refresh = RefreshToken.for_user(user)
        refresh['original_iat'] = int(timezone.now().timestamp())
        response = Response(
            {
                "detail": "Acesso ativado.",
                "refresh": str(refresh),
                "access": str(refresh.access_token),
                "user": {"id": user.id, "email": user.email, "role": user.role},
                "company_id": str(company.uuid),
            },
            status=status.HTTP_201_CREATED,
        )
        set_auth_cookies(response, refresh)
        return response


class GoogleIdTokenLogin(APIView):
    """Login using a Google ID token from Google Identity Services."""

    authentication_classes = []
    permission_classes = []
    throttle_classes = [GoogleLoginThrottle]

    def post(self, request):
        token = request.data.get("id_token")
        if not token:
            record_login_event(
                request,
                None,
                method="google",
                success=False,
                failure_reason="TOKEN_MISSING",
                source="google_id_token_login",
            )
            logger.info(
                "google_id_login_guard",
                extra={
                    "event": "google_id_login_guard",
                    "reason_code": "TOKEN_MISSING",
                },
            )
            return Response({"detail": "id_token obrigatório."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            provider = get_auth_provider("google")
            identity = provider.authenticate(AuthCredentials(token=token))
            claims = identity.raw_claims
        except Exception:
            record_login_event(
                request,
                None,
                method="google",
                success=False,
                failure_reason="TOKEN_INVALID",
                source="google_id_token_login",
            )
            logger.info(
                "google_id_login_guard",
                extra={
                    "event": "google_id_login_guard",
                    "reason_code": "TOKEN_INVALID",
                },
            )
            return Response({"detail": "Token Google inválido."}, status=status.HTTP_400_BAD_REQUEST)

        email = claims.get("email")
        if not email:
            record_login_event(
                request,
                None,
                method="google",
                success=False,
                failure_reason="EMAIL_MISSING",
                source="google_id_token_login",
            )
            logger.info(
                "google_id_login_guard",
                extra={
                    "event": "google_id_login_guard",
                    "reason_code": "EMAIL_MISSING",
                },
            )
            return Response({"detail": "Email em falta."}, status=status.HTTP_400_BAD_REQUEST)

        if not claims.get("email_verified"):
            record_login_event(
                request,
                None,
                method="google",
                success=False,
                failure_reason="EMAIL_NOT_VERIFIED",
                source="google_id_token_login",
            )
            return Response({"detail": "Email Google não verificado."}, status=status.HTTP_400_BAD_REQUEST)

        normalized_google_email = email.lower().strip()
        if not is_allowed_school_email(normalized_google_email):
            record_login_event(
                request,
                None,
                method="google",
                success=False,
                failure_reason="NON_SCHOOL_DOMAIN",
                source="google_id_token_login",
            )
            return Response(
                {"detail": f"Login Google exclusivo para contas escolares (@{get_school_email_domain()}). Para empresas use o Login de Empresa."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if email_conflict(normalized_google_email):
            record_login_event(
                request,
                None,
                method="google",
                success=False,
                failure_reason="DUPLICATE_EMAIL",
                source="google_id_token_login",
            )
            return _duplicate_email_response(normalized_google_email)

        existing_user = get_unique_user_by_email(normalized_google_email)
        if existing_user:
            if existing_user.role == "company" and not existing_user.is_superuser:
                record_login_event(
                    request,
                    existing_user,
                    method="google",
                    success=False,
                    failure_reason="COMPANY_BLOCKED",
                    source="google_id_token_login",
                )
                return Response(
                    {"detail": "Contas de empresa não podem autenticar via Google."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            if existing_user.is_superuser:
                logger.warning(
                    "system_admin_login",
                    extra={
                        "event": "system_admin_login",
                        "user_id": existing_user.id,
                        "email": _mask_email(existing_user.email),
                        "source": "google_id_token_login",
                    },
                )
            refresh = RefreshToken.for_user(existing_user)
            refresh['original_iat'] = int(timezone.now().timestamp())
            access = refresh.access_token
            update_existing_google_user_from_claims(existing_user, claims)
            update_last_login(None, existing_user)
            record_login_event(
                request,
                existing_user,
                method="google",
                success=True,
                source="google_id_token_login",
            )
            response = Response(
                {
                    "refresh": str(refresh),
                    "access": str(access),
                    "user": {
                        "id": existing_user.id,
                        "email": existing_user.email,
                        "role": getattr(existing_user, "role", None),
                        "effective_role": policy_roles.effective_role(existing_user),
                        "is_superuser": bool(existing_user.is_superuser),
                        "first_name": existing_user.first_name,
                        "last_name": existing_user.last_name,
                        "picture": existing_user.picture,
                    },
                }
            )
            set_auth_cookies(response, str(refresh))
            return response

        is_student = matches_student_email(normalized_google_email)

        if not is_student:
            v2_invite = Invite.objects.filter(
                email__iexact=normalized_google_email,
                status=Invite.STATUS_PENDING,
                expires_at__gt=timezone.now(),
            ).first()
            if v2_invite and (v2_invite.target_role or v2_invite.role) in {"course_director", "staff_technician"}:
                role = role_from_target(v2_invite.target_role or v2_invite.role)
                accepted_v2_invite = False
                with transaction.atomic():
                    locked_invite = Invite.objects.select_for_update().filter(pk=v2_invite.pk).first()
                    if not locked_invite:
                        return Response({"detail": "Convite inválido."}, status=status.HTTP_400_BAD_REQUEST)
                    user = get_unique_user_by_email(normalized_google_email, for_update=True)
                    if not user:
                        user = create_google_user_from_claims(
                            email=normalized_google_email,
                            role=role,
                            claims=claims,
                        )
                    update_google_staff_user_from_claims(user, role=role, claims=claims)
                    if role == "director":
                        director_profile = ensure_director_identity(user)
                        assign_director_courses_from_v2_invite(director_profile, locked_invite)
                    if locked_invite.status == Invite.STATUS_PENDING:
                        locked_invite.status = Invite.STATUS_ACCEPTED
                        locked_invite.accepted_at = timezone.now()
                        locked_invite.accepted_by = user
                        locked_invite.save(update_fields=["status", "accepted_at", "accepted_by"])
                        accepted_v2_invite = True
                if accepted_v2_invite:
                    scope_year = SchoolYear.objects.filter(code=(v2_invite.scope_school_year or "").strip()).first()
                    domain_audit.log(
                        "invite_accepted",
                        actor=user,
                        entity=v2_invite,
                        school_year=scope_year,
                        course=v2_invite.scope_course,
                        metadata={
                            "invite_id": str(v2_invite.id),
                            "invite_type": v2_invite.role,
                            "invited_email": v2_invite.email,
                            "resulting_role": role,
                            "target_role": v2_invite.target_role or v2_invite.role,
                            "scope_school_year": v2_invite.scope_school_year or "",
                            "scope_course_id": v2_invite.scope_course_id,
                        },
                    )
                invite_courses = InviteCourse.objects.filter(invite=v2_invite).values_list("course_id", flat=True)
                logger.info(
                    "v2_staff_invite_accepted_on_login",
                    extra={
                        "event": "v2_staff_invite_accepted_on_login",
                        "invite_id": str(v2_invite.id),
                        "invitee_email": _mask_email(v2_invite.email),
                        "target_role": v2_invite.target_role or v2_invite.role,
                        "course_ids": list(invite_courses),
                        "ip": get_client_ip(request),
                        "user_agent": get_user_agent(request),
                    },
                )
                refresh = RefreshToken.for_user(user)
                refresh['original_iat'] = int(timezone.now().timestamp())
                access = refresh.access_token
                update_last_login(None, user)
                record_login_event(
                    request,
                    user,
                    method="google",
                    success=True,
                    source="google_id_token_login",
                )
                response = Response({
                    "refresh": str(refresh),
                    "access": str(access),
                    "user": {
                        "id": user.id,
                        "email": user.email,
                        "role": getattr(user, "role", None),
                        "effective_role": policy_roles.effective_role(user),
                        "is_superuser": bool(user.is_superuser),
                        "first_name": user.first_name,
                        "last_name": user.last_name,
                        "picture": user.picture,
                    }
                })
                set_auth_cookies(response, str(refresh))
                return response
            try:
                invitation = require_valid_invitation(
                    normalized_google_email,
                    allowed_roles=["director", "super_director", "staff_technician", "student"],
                )
            except PermissionDenied as exc:
                record_login_event(
                    request,
                    None,
                    method="google",
                    success=False,
                    failure_reason="INVITATION_REQUIRED",
                    source="google_id_token_login",
                )
                return Response({"detail": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        else:
            invitation = get_active_invitation_for_email(
                normalized_google_email,
                allowed_roles=["student"],
            )

        with transaction.atomic():
            role = "student" if is_student else invitation.role
            process_number = extract_process_number(normalized_google_email) if role == "student" else ""
            user = create_google_user_from_claims(
                email=normalized_google_email,
                role=role,
                claims=claims,
                process_number=process_number,
            )

            if role == "student":
                ensure_invited_student_profile(user, process_number=process_number, invitation=invitation)
            elif role in ["director", "super_director", "platform_admin"]:
                director_profile = ensure_director_profile(user, role=role)
                if role == "director" and invitation:
                    assign_director_courses_from_legacy_invitation(director_profile, invitation)

            if invitation:
                accept_invitation(invitation)
                domain_audit.log(
                    "invite_accepted",
                    actor=user,
                    entity=invitation,
                    metadata={
                        "invite_id": invitation.id,
                        "invite_type": invitation.role,
                        "invited_email": invitation.email,
                        "resulting_role": role,
                        "target_role": invitation.target_role or invitation.role,
                    },
                )

        refresh = RefreshToken.for_user(user)
        refresh['original_iat'] = int(timezone.now().timestamp())
        access = refresh.access_token
        update_last_login(None, user)
        record_login_event(
            request,
            user,
            method="google",
            success=True,
            source="google_id_token_login",
        )

        response = Response({
            "refresh": str(refresh),
            "access": str(access),
            "user": {
                "id": user.id,
                "email": user.email,
                "role": getattr(user, "role", None),
                "effective_role": policy_roles.effective_role(user),
                "is_superuser": bool(user.is_superuser),
                "first_name": user.first_name,
                "last_name": user.last_name,
                "picture": user.picture,
            }
        })
        set_auth_cookies(response, str(refresh))
        return response

class StudentListView(ListAPIView):
    permission_classes = [IsAuthenticated, IsDirectorOrSuperDirector]
    serializer_class = StudentListSerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        try:
            context["effective_school_year"] = get_effective_school_year(self.request)
        except (ValidationError, ActiveSchoolYearResolutionError):
            context["effective_school_year"] = None
        return context

    def _apply_internship_status_filter(self, qs, *, year):
        requested = (self.request.query_params.get("internship_status") or "").strip().lower()
        if not requested:
            return qs
        valid_statuses = {
            "no_internship",
            "proposal_pending",
            "assigned",
            "in_progress",
            "completed",
        }
        if requested not in valid_statuses:
            return qs.none()

        today = timezone.localdate()
        assignment_base = InternshipAssignment.objects.filter(
            enrollment__student_profile__user_id=OuterRef("pk"),
            enrollment__school_year=year,
        )
        placement_base = InternshipPlacement.objects.filter(
            student_id=OuterRef("pk"),
            academic_year=year.code,
        )
        application_base = CandidateApplication.objects.filter(
            student_id=OuterRef("pk"),
            school_year=year,
            status__in=[
                CandidateApplication.STATUS_APPLIED,
                CandidateApplication.STATUS_SHORTLISTED,
            ],
        )

        if requested == "completed":
            return qs.filter(
                Exists(assignment_base.filter(status=InternshipAssignment.STATUS_COMPLETED))
                | Exists(placement_base.filter(status=InternshipPlacement.STATUS_FINISHED))
            )
        if requested == "assigned":
            return qs.filter(
                Exists(
                    assignment_base.filter(
                        status=InternshipAssignment.STATUS_ACCEPTED,
                    ).filter(
                        Q(internship__final_start_date__gt=today)
                        | (Q(internship__final_start_date__isnull=True) & Q(internship__start_date__gt=today))
                    )
                )
                | Exists(placement_base.filter(status=InternshipPlacement.STATUS_PLANNED))
            )
        if requested == "in_progress":
            return qs.filter(
                Exists(
                    assignment_base.filter(
                        status__in=[
                            InternshipAssignment.STATUS_ACCEPTED,
                            InternshipAssignment.STATUS_INTERRUPTION_REQUESTED,
                            InternshipAssignment.STATUS_INTERRUPTED,
                            InternshipAssignment.STATUS_CLOSED_EARLY,
                        ],
                    ).exclude(
                        Q(status=InternshipAssignment.STATUS_ACCEPTED)
                        & (
                            Q(internship__final_start_date__gt=today)
                            | (Q(internship__final_start_date__isnull=True) & Q(internship__start_date__gt=today))
                        )
                    )
                )
                | Exists(placement_base.filter(status=InternshipPlacement.STATUS_ACTIVE))
            )
        if requested == "proposal_pending":
            return qs.filter(
                Exists(assignment_base.filter(status=InternshipAssignment.STATUS_PROPOSED))
                | Exists(application_base)
            ).exclude(
                Exists(
                    assignment_base.filter(
                        status__in=[
                            InternshipAssignment.STATUS_ACCEPTED,
                            InternshipAssignment.STATUS_COMPLETED,
                        ]
                    )
                )
            )

        meaningful_assignment = assignment_base.filter(
            status__in=[
                InternshipAssignment.STATUS_PROPOSED,
                InternshipAssignment.STATUS_ACCEPTED,
                InternshipAssignment.STATUS_INTERRUPTION_REQUESTED,
                InternshipAssignment.STATUS_INTERRUPTED,
                InternshipAssignment.STATUS_CLOSED_EARLY,
                InternshipAssignment.STATUS_COMPLETED,
            ]
        )
        meaningful_placement = placement_base.filter(
            status__in=[
                InternshipPlacement.STATUS_PLANNED,
                InternshipPlacement.STATUS_ACTIVE,
                InternshipPlacement.STATUS_FINISHED,
            ]
        )
        return qs.exclude(Exists(meaningful_assignment)).exclude(Exists(meaningful_placement)).exclude(Exists(application_base))

    def get_queryset(self):
        year = get_effective_school_year(self.request)
        search = (self.request.query_params.get("search") or "").strip()
        enrollments = StudentEnrollment.objects.select_related("course", "school_year").filter(school_year=year)
        qs = (
            User.objects.filter(role="student")
            .select_related("student_profile", "student_profile__details")
            .prefetch_related(Prefetch("student_profile__enrollments", queryset=enrollments, to_attr="current_enrollments"))
        )
        acting_context = get_request_acting_context(self.request, self.request.user)
        if self.request.user.is_staff:
            pass
        elif acting_context in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}:
            scope_entries = get_course_scope_entries_for_context(
                self.request.user,
                acting_context,
                school_year=year.code,
            )
            qs = filter_queryset_by_course_scope_entries(
                qs,
                scope_entries,
                course_field="student_profile__enrollments__course_id",
                curricular_year_field="student_profile__enrollments__curricular_year",
                class_group_ref_field="student_profile__enrollments__class_group_ref_id",
                class_group_field="student_profile__enrollments__class_group",
                require_class_scope=(acting_context == DIRECTOR_CONTEXT),
            )
        else:
            qs = qs.none()
        qs = qs.filter(student_profile__enrollments__school_year=year).distinct()
        has_assignment = (self.request.query_params.get("has_assignment") or "").strip().lower()
        if has_assignment in {"true", "false"}:
            from internships.models import InternshipAssignment

            assignment_exists = InternshipAssignment.objects.filter(
                enrollment__student_profile__user_id=OuterRef("pk"),
                enrollment__school_year=year,
                status__in=_blocking_assignment_statuses(),
            )
            qs = qs.annotate(has_assignment=Exists(assignment_exists)).filter(has_assignment=(has_assignment == "true"))
        qs = self._apply_internship_status_filter(qs, year=year)
        if search:
            qs = qs.filter(
                Q(email__icontains=search)
                | Q(username__icontains=search)
                | Q(first_name__icontains=search)
                | Q(last_name__icontains=search)
                | Q(student_profile__details__full_name__icontains=search)
                | Q(student_profile__details__student_number__icontains=search)
            )
        return qs.order_by("email")

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        if _is_csv_export(request):
            serializer = self.get_serializer(queryset, many=True)
            rows = [
                [
                    item.get("full_name", ""),
                    item.get("email", ""),
                    item.get("student_number", ""),
                    item.get("course", ""),
                    item.get("class_group", ""),
                    item.get("curricular_year", ""),
                    item.get("status", ""),
                    item.get("internship_status", ""),
                    item.get("internship_status_label", ""),
                    item.get("school_year", ""),
                ]
                for item in serializer.data
            ]
            return _csv_response(
                filename="students.csv",
                headers=[
                    "full_name",
                    "email",
                    "student_number",
                    "course",
                    "class_group",
                    "curricular_year",
                    "status",
                    "internship_status",
                    "internship_status_label",
                    "school_year",
                ],
                rows=rows,
            )
        return super().list(request, *args, **kwargs)


class StudentDetailView(APIView):
    permission_classes = [IsAuthenticated, IsDirectorOrSuperDirector]

    def _load_scoped_student_context(self, request, student_id: int):
        student = get_object_or_404(
            User.objects.select_related("student_profile", "student_profile__details"),
            pk=student_id,
            role="student",
        )
        profile = getattr(student, "student_profile", None)
        if not profile:
            raise Http404("Estudante não encontrado.")

        year = get_effective_school_year(request)
        history_qs = (
            StudentEnrollment.objects.select_related("school_year", "course", "previous_course", "student_profile", "student_profile__user")
            .filter(student_profile=profile)
            .order_by("-school_year__starts_on", "-updated_at")
        )

        if request.user.is_staff:
            scoped_history = list(history_qs)
        else:
            scoped_history = []
            for enrollment in history_qs:
                if policy.student_in_scope(
                    student,
                    request.user,
                    school_year=enrollment.school_year.code,
                    request=request,
                ):
                    scoped_history.append(enrollment)

        if not scoped_history:
            raise PermissionDenied("Sem permissões para este estudante.")

        current_enrollment = next((item for item in scoped_history if item.school_year.code == year.code), None)
        return student, profile, year, scoped_history, current_enrollment

    def get(self, request, student_id: int):
        student, _profile, year, scoped_history, current_enrollment = self._load_scoped_student_context(request, student_id)
        invite_history = []
        invite_qs = (
            Invite.objects.filter(target_role="student", email__iexact=student.email)
            .select_related("scope_course")
            .order_by("-created_at")
        )
        for invite in invite_qs:
            scope_course_id = getattr(invite, "scope_course_id", None)
            scope_school_year = (getattr(invite, "scope_school_year", "") or "").strip()
            if not scope_course_id or not scope_school_year:
                continue
            if scope_school_year != year.code:
                continue
            if request.user.is_staff or policy.can_manage_course(
                request.user,
                scope_course_id,
                school_year=scope_school_year,
                request=request,
            ):
                invite_history.append(invite)
            if len(invite_history) >= 10:
                break
        serializer = StudentDetailSerializer(
            student,
            context={
                "request": request,
                "effective_school_year": year,
                "current_enrollment": current_enrollment,
                "enrollment_history": scoped_history,
                "invite_history": invite_history,
            },
        )
        return Response(serializer.data)

    def patch(self, request, student_id: int):
        student, profile, year, scoped_history, current_enrollment = self._load_scoped_student_context(request, student_id)
        serializer = StudentAdministrativeUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        if "student_number" in data and data["student_number"]:
            duplicate = StudentProfile.objects.filter(student_number=data["student_number"]).exclude(pk=profile.pk).exists()
            if duplicate:
                raise ValidationError({"student_number": "Número de processo já existe no sistema."})

        details, _ = StudentDetails.objects.get_or_create(
            profile=profile,
            defaults={
                "full_name": (student.get_full_name() or student.email or "").strip(),
                "student_number": profile.student_number or "",
                "nif": "",
                "curso": profile.curso or "",
            },
        )

        update_user_fields = []
        update_profile_fields = []
        update_detail_fields = []

        if "full_name" in data:
            details.full_name = data["full_name"]
            update_detail_fields.append("full_name")
            first, _, last = data["full_name"].partition(" ")
            student.first_name = first
            student.last_name = last
            update_user_fields.extend(["first_name", "last_name"])

        if "student_number" in data:
            profile.student_number = data["student_number"]
            details.student_number = data["student_number"]
            update_profile_fields.append("student_number")
            update_detail_fields.append("student_number")

        if "nif" in data:
            details.nif = data["nif"]
            update_detail_fields.append("nif")

        if update_user_fields:
            student.save(update_fields=sorted(set(update_user_fields)))
        if update_profile_fields:
            profile.save(update_fields=sorted(set(update_profile_fields)))
        if update_detail_fields:
            details.save(update_fields=sorted(set(update_detail_fields)))
        student = User.objects.select_related("student_profile", "student_profile__details").get(pk=student.pk)

        response_serializer = StudentDetailSerializer(
            student,
            context={
                "request": request,
                "effective_school_year": year,
                "current_enrollment": current_enrollment,
                "enrollment_history": scoped_history,
                "invite_history": [],
            },
        )
        return Response(response_serializer.data)

    def put(self, request, student_id: int):
        return self.patch(request, student_id)


class DirectorCoursesMeView(APIView):
    permission_classes = [IsAuthenticated, IsDirectorOrSuperDirector]

    def get(self, request):
        # Compatibility endpoint: expose the caller's effective course scope
        # after policy resolution. Group-based annual scope is canonical;
        # DirectorCourse remains only as a fallback inside scope helpers.
        year = get_effective_school_year(request)
        acting_context = get_request_acting_context(request, request.user)
        scope_entries = get_course_scope_entries_for_context(request.user, acting_context, school_year=year.code)
        if scope_entries is None:
            qs = Course.objects.filter(active=True)
            scope_by_course = {}
        elif not scope_entries:
            return Response([])
        else:
            course_ids = {entry["course_id"] for entry in scope_entries}
            qs = Course.objects.filter(id__in=course_ids)
            scope_by_course = {
                entry["course_id"]: sorted(entry.get("curricular_years") or [])
                for entry in scope_entries
            }
        active_curricular_years = list(
            CurricularYear.objects.filter(
                is_active=True,
                value__in=SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES,
            ).order_by("ordering", "value").values(
                "id",
                "value",
                "label",
                "ordering",
            )
        )
        serializer = CourseSerializer(qs.order_by("name"), many=True)
        data = []
        for item in serializer.data:
            course_id = item["id"]
            scoped_values = scope_by_course.get(course_id, [])
            scoped_lookup = set(scoped_values)
            unrestricted = not scoped_values
            item["curricular_year_scope_unrestricted"] = unrestricted
            item["curricular_years"] = (
                active_curricular_years
                if unrestricted
                else [year_item for year_item in active_curricular_years if year_item["value"] in scoped_lookup]
            )
            data.append(item)
        return Response(data)


class CurricularYearOptionsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = CurricularYear.objects.filter(
            is_active=True,
            value__in=SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES,
        ).order_by("ordering", "value")
        return Response(
            [
                {
                    "id": item.id,
                    "value": item.value,
                    "label": item.label,
                    "ordering": item.ordering,
                }
                for item in qs
            ]
        )


class DirectorOnboardingInterestView(APIView):
    permission_classes = [IsAuthenticated]

    def _profile(self, user):
        if getattr(user, "role", None) not in {"director", "course_director"}:
            raise PermissionDenied("Not allowed.")
        profile, _ = DirectorProfile.objects.get_or_create(user=user)
        return profile

    def _payload(self, request, profile):
        acting_context = get_request_acting_context(request, request.user)
        try:
            effective_year = get_effective_school_year(request)
            school_year_code = getattr(effective_year, "code", None)
        except (ValidationError, ActiveSchoolYearResolutionError):
            school_year_code = None
        scope_entries = get_course_scope_entries_for_context(
            request.user,
            acting_context,
            school_year=school_year_code,
        )
        has_scope = bool(scope_entries)
        course = profile.onboarding_preferred_course
        return {
            "has_operational_scope": has_scope,
            "onboarding_interest_submitted": bool(profile.onboarding_interest_submitted_at),
            "course_options": [
                {
                    "id": item.id,
                    "name": item.name,
                    "code": item.code,
                }
                for item in Course.objects.filter(active=True).order_by("name", "code")
            ],
            "preferred_course": (
                {
                    "id": course.id,
                    "name": course.name,
                    "code": course.code,
                }
                if course
                else None
            ),
            "preferred_area_text": profile.onboarding_preferred_area_text,
            "note": profile.onboarding_note,
            "submitted_at": profile.onboarding_interest_submitted_at,
        }

    def get(self, request):
        profile = self._profile(request.user)
        return Response(self._payload(request, profile))

    def post(self, request):
        profile = self._profile(request.user)
        preferred_course_id = request.data.get("preferred_course") or request.data.get("preferred_course_id")
        preferred_area_text = (request.data.get("preferred_area_text") or request.data.get("preferred_area") or "").strip()
        note = (request.data.get("note") or "").strip()
        course = None
        if preferred_course_id:
            try:
                preferred_course_id = int(preferred_course_id)
            except (TypeError, ValueError):
                raise ValidationError({"preferred_course": "Curso inválido."})
            course = Course.objects.filter(pk=preferred_course_id, active=True).first()
            if not course:
                raise ValidationError({"preferred_course": "Curso inválido."})
        if not course and not preferred_area_text:
            raise ValidationError({"preferred_course": "Indique a área de interesse."})
        profile.onboarding_preferred_course = course
        profile.onboarding_preferred_area_text = preferred_area_text
        profile.onboarding_note = note
        profile.onboarding_interest_submitted_at = timezone.now()
        profile.save(
            update_fields=[
                "onboarding_preferred_course",
                "onboarding_preferred_area_text",
                "onboarding_note",
                "onboarding_interest_submitted_at",
            ]
        )

        course_label = ""
        if course:
            course_label = course.code and f"{course.name} ({course.code})" or course.name
        interest_label = course_label or preferred_area_text
        recipients = User.objects.filter(role="super_director", is_active=True).exclude(pk=request.user.pk)
        notifications = [
            Notification(
                recipient=recipient,
                type="director_onboarding_interest_submitted",
                title="Interesse de Diretor recebido",
                message=f"O Diretor {request.user.get_full_name() or request.user.email} aceitou o convite e indicou interesse em {interest_label}.",
                link="/super-director/director-assignments",
                metadata={
                    "director_id": request.user.id,
                    "director_email": request.user.email,
                    "preferred_course_id": getattr(course, "id", None),
                    "preferred_course_name": course_label,
                    "preferred_area_text": preferred_area_text,
                },
            )
            for recipient in recipients
        ]
        if notifications:
            Notification.objects.bulk_create(notifications)
            profile.onboarding_interest_notified_at = timezone.now()
            profile.save(update_fields=["onboarding_interest_notified_at"])
        return Response(self._payload(request, profile), status=status.HTTP_200_OK)


class StudentEnrollmentListView(ListCreateAPIView):
    permission_classes = [IsAuthenticated]
    pagination_class = DefaultPagination

    def get_serializer_class(self):
        if self.request.method == "POST":
            return StudentEnrollmentWriteSerializer
        return StudentEnrollmentSerializer

    def get_queryset(self):
        year = get_effective_school_year(self.request)
        user = self.request.user
        acting_context = get_request_acting_context(self.request, user)
        qs = StudentEnrollment.objects.select_related(
            "student_profile",
            "student_profile__user",
            "school_year",
            "course",
            "previous_course",
            "changed_course_by",
        ).filter(school_year=year)

        if user.is_staff:
            scoped = qs
        elif acting_context in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}:
            scope_entries = get_course_scope_entries_for_context(
                user,
                acting_context,
                school_year=year.code,
            )
            # ``None`` -> unrestricted (super_director platform-global scope);
            # empty list -> no scope at all (deny).
            if scope_entries is not None and not scope_entries:
                return qs.none()
            scoped = filter_queryset_by_course_scope_entries(
                qs,
                scope_entries,
                require_class_scope=(acting_context == DIRECTOR_CONTEXT),
            )
        elif user.role == "staff_technician":
            course_ids = get_technician_course_ids(user, school_year=year.code)
            if not course_ids:
                return qs.none()
            scoped = qs.filter(course_id__in=course_ids)
        elif user.role == "student":
            profile = getattr(user, "student_profile", None)
            if not profile:
                return qs.none()
            scoped = qs.filter(student_profile=profile)
        else:
            raise PermissionDenied("Not allowed.")

        student_id = (self.request.query_params.get("student_id") or "").strip()
        if student_id and (
            user.is_staff
            or acting_context in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}
            or user.role == "staff_technician"
        ):
            scoped = scoped.filter(student_profile__user_id=student_id)

        course = (self.request.query_params.get("course") or "").strip()
        if course:
            if course.isdigit():
                scoped = scoped.filter(course_id=int(course))
            else:
                scoped = scoped.filter(
                    Q(course__code__icontains=course)
                    | Q(course__name__icontains=course)
                )

        status_param = (self.request.query_params.get("status") or "").strip().lower()
        if status_param:
            valid_statuses = {choice[0] for choice in StudentEnrollment.STATUS_CHOICES}
            if status_param in valid_statuses:
                scoped = scoped.filter(status=status_param)

        search = (self.request.query_params.get("search") or "").strip()
        if search:
            scoped = scoped.filter(
                Q(student_profile__user__email__icontains=search)
                | Q(student_profile__user__first_name__icontains=search)
                | Q(student_profile__user__last_name__icontains=search)
                | Q(student_profile__details__full_name__icontains=search)
                | Q(student_profile__details__student_number__icontains=search)
                | Q(student_profile__student_number__icontains=search)
                | Q(course__name__icontains=search)
                | Q(course__code__icontains=search)
                | Q(class_group__icontains=search)
            )
        return scoped.order_by("student_profile__user__email")

    def _sync_profile_compatibility(self, enrollment):
        try:
            effective_year = get_effective_school_year(self.request)
        except (ValidationError, ActiveSchoolYearResolutionError):
            return
        if not effective_year or enrollment.school_year_id != effective_year.id:
            return
        profile = enrollment.student_profile
        dirty_fields = []
        if profile.course_id != enrollment.course_id:
            profile.course = enrollment.course
            dirty_fields.append("course")
        course_name = getattr(enrollment.course, "name", "") if enrollment.course else ""
        if course_name and profile.curso != course_name:
            profile.curso = course_name
            dirty_fields.append("curso")
        if profile.class_group != enrollment.class_group:
            profile.class_group = enrollment.class_group
            dirty_fields.append("class_group")
        if profile.ano != enrollment.curricular_year:
            profile.ano = enrollment.curricular_year
            dirty_fields.append("ano")
        if profile.school_year != enrollment.school_year.code:
            profile.school_year = enrollment.school_year.code
            dirty_fields.append("school_year")
        if dirty_fields:
            profile.save(update_fields=dirty_fields)

    def post(self, request, *args, **kwargs):
        if not request.user.is_staff and get_request_acting_context(request, request.user) != SUPER_DIRECTOR_CONTEXT:
            raise PermissionDenied("Not allowed.")
        serializer = self.get_serializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        enrollment = serializer.save()
        self._sync_profile_compatibility(enrollment)
        domain_audit.log(
            "student_enrollment_created",
            actor=request.user,
            entity=enrollment,
            school_year=enrollment.school_year,
            course=enrollment.course,
            metadata={
                "student_id": enrollment.student_profile.user_id,
                "enrollment_id": enrollment.id,
                "status": enrollment.status,
            },
        )
        return Response(
            StudentEnrollmentSerializer(enrollment, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


def _course_scope_allows_curricular_year(user, acting_context, *, school_year, course_id, curricular_year, request):
    if curricular_year not in SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES:
        return False
    if user.is_staff:
        return True
    if acting_context not in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}:
        return False
    scope_entries = get_course_scope_entries_for_context(
        user,
        acting_context,
        school_year=school_year.code,
    )
    if scope_entries is None:
        return True
    for entry in scope_entries:
        if entry.get("course_id") != course_id:
            continue
        allowed_years = entry.get("curricular_years") or set()
        if not allowed_years or curricular_year in allowed_years:
            return True
    return False


class StudentEnrollmentRenewalView(APIView):
    permission_classes = [IsAuthenticated]

    def _sync_profile_compatibility(self, request, enrollment):
        try:
            effective_year = get_effective_school_year(request)
        except (ValidationError, ActiveSchoolYearResolutionError):
            return
        if not effective_year or enrollment.school_year_id != effective_year.id:
            return
        profile = enrollment.student_profile
        dirty_fields = []
        if profile.course_id != enrollment.course_id:
            profile.course = enrollment.course
            dirty_fields.append("course")
        course_name = getattr(enrollment.course, "name", "") if enrollment.course else ""
        if course_name and profile.curso != course_name:
            profile.curso = course_name
            dirty_fields.append("curso")
        if profile.class_group != enrollment.class_group:
            profile.class_group = enrollment.class_group
            dirty_fields.append("class_group")
        if profile.ano != enrollment.curricular_year:
            profile.ano = enrollment.curricular_year
            dirty_fields.append("ano")
        if profile.school_year != enrollment.school_year.code:
            profile.school_year = enrollment.school_year.code
            dirty_fields.append("school_year")
        if dirty_fields:
            profile.save(update_fields=dirty_fields)

    def post(self, request, *args, **kwargs):
        acting_context = get_request_acting_context(request, request.user)
        if not request.user.is_staff and acting_context not in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}:
            raise PermissionDenied("Not allowed.")

        serializer = StudentEnrollmentRenewalSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        previous_enrollment = data["previous_enrollment"]
        school_year = data["school_year"]
        course = data["course"]
        curricular_year = data["curricular_year"]

        next_allowed = _course_scope_allows_curricular_year(
            request.user,
            acting_context,
            school_year=school_year,
            course_id=course.id,
            curricular_year=curricular_year,
            request=request,
        )
        previous_allowed = _course_scope_allows_curricular_year(
            request.user,
            acting_context,
            school_year=previous_enrollment.school_year,
            course_id=previous_enrollment.course_id,
            curricular_year=previous_enrollment.curricular_year,
            request=request,
        )
        if not previous_allowed and not next_allowed:
            raise PermissionDenied("Sem permissões para renovar esta matrícula.")
        if not next_allowed:
            raise ValidationError({"curricular_year": "Não tem permissão para abrir este ano de escolaridade."})

        from internships.models import InternshipContinuationDecision

        with transaction.atomic():
            next_enrollment = StudentEnrollment.objects.create(
                student_profile=previous_enrollment.student_profile,
                school_year=school_year,
                course=course,
                class_group=data["class_group"],
                class_group_ref=data["class_group_ref"],
                curricular_year=curricular_year,
                status=data["status"],
                previous_course=previous_enrollment.course if previous_enrollment.course_id != course.id else None,
            )
            decision = None
            continuation_status = data.get("continuation_status")
            previous_assignment = data.get("previous_assignment")
            if continuation_status or previous_assignment:
                decision_status = continuation_status or InternshipContinuationDecision.STATUS_PENDING
                decision_kwargs = {}
                if decision_status in {
                    InternshipContinuationDecision.STATUS_APPROVED,
                    InternshipContinuationDecision.STATUS_REJECTED,
                }:
                    decision_kwargs = {"decided_by": request.user, "decided_at": timezone.now()}
                decision = InternshipContinuationDecision.objects.create(
                    previous_enrollment=previous_enrollment,
                    next_enrollment=next_enrollment,
                    previous_assignment=previous_assignment,
                    status=decision_status,
                    decision_note=data.get("continuation_note") or "",
                    created_by=request.user,
                    **decision_kwargs,
                )

        self._sync_profile_compatibility(request, next_enrollment)
        domain_audit.log(
            "student_enrollment_renewed",
            actor=request.user,
            entity=next_enrollment,
            school_year=next_enrollment.school_year,
            course=next_enrollment.course,
            metadata={
                "student_id": next_enrollment.student_profile.user_id,
                "previous_enrollment_id": previous_enrollment.id,
                "next_enrollment_id": next_enrollment.id,
                "continuation_decision_id": getattr(decision, "id", None),
                "continuation_status": getattr(decision, "status", None),
            },
        )
        payload = {
            "enrollment": StudentEnrollmentSerializer(next_enrollment, context={"request": request}).data,
            "continuation_decision": None,
        }
        if decision:
            payload["continuation_decision"] = {
                "id": decision.id,
                "status": decision.status,
                "decision_note": decision.decision_note,
                "previous_enrollment_id": decision.previous_enrollment_id,
                "next_enrollment_id": decision.next_enrollment_id,
                "previous_assignment_id": str(decision.previous_assignment_id) if decision.previous_assignment_id else None,
                "decided_at": decision.decided_at,
            }
        return Response(payload, status=status.HTTP_201_CREATED)


class StudentEnrollmentTransitionView(APIView):
    permission_classes = [IsAuthenticated]
    ACTIONS_REQUIRING_TARGET = {
        StudentEnrollmentTransitionDecision.ACTION_PROGRESS,
        StudentEnrollmentTransitionDecision.ACTION_RETAIN,
        StudentEnrollmentTransitionDecision.ACTION_CHANGE_CLASS,
    }
    TERMINAL_STATUS_BY_ACTION = {
        StudentEnrollmentTransitionDecision.ACTION_COMPLETE: StudentEnrollment.STATUS_COMPLETED,
        StudentEnrollmentTransitionDecision.ACTION_TRANSFER_OUT: StudentEnrollment.STATUS_TRANSFERRED_OUT,
        StudentEnrollmentTransitionDecision.ACTION_DO_NOT_ENROLL: StudentEnrollment.STATUS_NOT_ENROLLED_NEXT_YEAR,
    }

    def _resolve_required_params(self, request):
        source_code = (request.query_params.get("source_school_year") or request.data.get("source_school_year") or "").strip()
        target_code = (request.query_params.get("target_school_year") or request.data.get("target_school_year") or "").strip()
        source_id = request.query_params.get("source_school_year_id") or request.data.get("source_school_year_id")
        target_id = request.query_params.get("target_school_year_id") or request.data.get("target_school_year_id")
        course_id = request.query_params.get("course_id") or request.data.get("course_id")
        curricular_year = request.query_params.get("curricular_year") or request.data.get("curricular_year")
        if not source_code and not source_id:
            raise ValidationError({"source_school_year": "Selecione o ano letivo de origem."})
        if not target_code and not target_id:
            raise ValidationError({"target_school_year": "Selecione o ano letivo de destino."})
        if not course_id:
            raise ValidationError({"course_id": "Selecione o curso."})
        if not curricular_year:
            raise ValidationError({"curricular_year": "Selecione o ano de escolaridade de origem."})
        try:
            source_year = SchoolYear.objects.get(pk=int(source_id)) if source_id else SchoolYear.objects.get(code=source_code)
            target_year = SchoolYear.objects.get(pk=int(target_id)) if target_id else SchoolYear.objects.get(code=target_code)
        except (SchoolYear.DoesNotExist, TypeError, ValueError):
            raise ValidationError({"school_year": "Ano letivo inválido."})
        try:
            course_id = int(course_id)
            curricular_year = int(curricular_year)
        except (TypeError, ValueError):
            raise ValidationError({"detail": "Curso ou ano de escolaridade inválido."})
        if curricular_year not in SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES:
            raise ValidationError({"curricular_year": "Ano de escolaridade fora do âmbito SIGEE atual."})
        if source_year.id == target_year.id:
            raise ValidationError({"target_school_year": "O ano letivo de destino tem de ser diferente da origem."})
        return source_year, target_year, course_id, curricular_year

    def _ensure_scope(self, request, school_year, course_id, curricular_year, message):
        acting_context = get_request_acting_context(request, request.user)
        if request.user.is_staff:
            return
        if acting_context not in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}:
            raise PermissionDenied("Not allowed.")
        if not _course_scope_allows_curricular_year(
            request.user,
            acting_context,
            school_year=school_year,
            course_id=course_id,
            curricular_year=curricular_year,
            request=request,
        ):
            raise PermissionDenied(message)

    def _ensure_destination_class_group_scope(self, request, class_group):
        acting_context = get_request_acting_context(request, request.user)
        if request.user.is_staff:
            return
        if acting_context == SUPER_DIRECTOR_CONTEXT:
            self._ensure_scope(
                request,
                class_group.school_year,
                class_group.course_id,
                class_group.curricular_year,
                "Sem permissões para criar matrícula na turma destino.",
            )
            return
        if acting_context != DIRECTOR_CONTEXT:
            raise PermissionDenied("Not allowed.")
        scope_entries = get_course_scope_entries_for_context(
            request.user,
            acting_context,
            school_year=class_group.school_year.code,
        )
        for entry in scope_entries or []:
            if entry.get("course_id") != class_group.course_id:
                continue
            allowed_years = entry.get("curricular_years") or set()
            if allowed_years and class_group.curricular_year not in allowed_years:
                continue
            class_group_ids = entry.get("class_group_ids")
            if class_group_ids is not None and class_group.id in class_group_ids:
                return
        raise PermissionDenied("Não tem âmbito atribuído para a turma destino.")

    def _final_curricular_year_for_course(self, course):
        configured = max(1, int(getattr(course, "final_curricular_year", None) or 3))
        return min(configured, max(SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES))

    def _default_action(self, enrollment):
        if int(enrollment.curricular_year or 0) >= self._final_curricular_year_for_course(enrollment.course):
            return "complete"
        return "progress"

    def _target_curricular_year_for_action(self, enrollment, action):
        source_year = int(enrollment.curricular_year or 0)
        if action in {
            StudentEnrollmentTransitionDecision.ACTION_PROGRESS,
            StudentEnrollmentTransitionDecision.ACTION_CHANGE_CLASS,
        }:
            return source_year + 1
        if action == StudentEnrollmentTransitionDecision.ACTION_RETAIN:
            return source_year
        return None

    def _allowed_actions(self, enrollment):
        terminal_actions = [
            StudentEnrollmentTransitionDecision.ACTION_TRANSFER_OUT,
            StudentEnrollmentTransitionDecision.ACTION_DO_NOT_ENROLL,
        ]
        if self._default_action(enrollment) == "complete":
            return [
                StudentEnrollmentTransitionDecision.ACTION_COMPLETE,
                StudentEnrollmentTransitionDecision.ACTION_RETAIN,
                *terminal_actions,
            ]
        return [
            StudentEnrollmentTransitionDecision.ACTION_PROGRESS,
            StudentEnrollmentTransitionDecision.ACTION_RETAIN,
            StudentEnrollmentTransitionDecision.ACTION_CHANGE_CLASS,
            *terminal_actions,
        ]

    def _candidate_queryset(self, request):
        source_year, target_year, course_id, curricular_year = self._resolve_required_params(request)
        self._ensure_scope(
            request,
            source_year,
            course_id,
            curricular_year,
            "Sem permissões para transitar alunos deste ano de escolaridade.",
        )
        qs = (
            StudentEnrollment.objects.select_related(
                "student_profile",
                "student_profile__user",
                "student_profile__details",
                "school_year",
                "course",
                "class_group_ref",
            )
            .filter(
                school_year=source_year,
                course_id=course_id,
                curricular_year=curricular_year,
                status=StudentEnrollment.STATUS_ENROLLED,
            )
            .order_by("class_group", "student_profile__details__full_name", "student_profile__user__email")
        )
        acting_context = get_request_acting_context(request, request.user)
        if not request.user.is_staff and acting_context in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}:
            scope_entries = get_course_scope_entries_for_context(
                request.user,
                acting_context,
                school_year=source_year.code,
            )
            qs = filter_queryset_by_course_scope_entries(qs, scope_entries)
        source_class_group_id = request.query_params.get("source_class_group_id") or request.data.get("source_class_group_id")
        if source_class_group_id:
            try:
                source_class_group_id = int(source_class_group_id)
            except (TypeError, ValueError):
                raise ValidationError({"source_class_group_id": "Selecione uma turma origem válida."})
            qs = qs.filter(class_group_ref_id=source_class_group_id)
        else:
            class_group = (request.query_params.get("class_group") or request.data.get("class_group") or "").strip()
            if class_group:
                qs = qs.filter(class_group=class_group)
        existing_next = StudentEnrollment.objects.filter(
            student_profile_id=OuterRef("student_profile_id"),
            school_year=target_year,
        )
        return qs.annotate(has_target_enrollment=Exists(existing_next)), source_year, target_year

    def _suggested_target_placement(self, enrollment, target_year, target_curricular_year):
        if target_curricular_year is None:
            return None
        source_class_group = enrollment.class_group_ref
        turma_id = getattr(source_class_group, "turma_id", None) if source_class_group else None
        if not turma_id:
            return None
        return (
            ClassGroup.objects
            .filter(
                school_year=target_year,
                turma_id=turma_id,
                curricular_year=target_curricular_year,
                is_active=True,
            )
            .only("id", "code", "label")
            .first()
        )

    def _serialize_candidate(self, enrollment, target_year):
        details = getattr(enrollment.student_profile, "details", None)
        user = enrollment.student_profile.user
        full_name = (getattr(details, "full_name", "") or user.get_full_name() or user.email or "").strip()
        student_number = getattr(details, "student_number", "") or enrollment.student_profile.student_number or ""
        full_name = normalize_student_display_name(full_name, email=user.email, process_number=student_number)
        has_target = bool(getattr(enrollment, "has_target_enrollment", False))
        suggested_action = self._default_action(enrollment)
        target_curricular_year = self._target_curricular_year_for_action(enrollment, suggested_action)
        eligible = suggested_action == "complete" or not has_target
        suggested_target_placement = self._suggested_target_placement(enrollment, target_year, target_curricular_year)
        return {
            "previous_enrollment_id": enrollment.id,
            "student_id": enrollment.student_profile.user_id,
            "student_name": full_name,
            "student_email": user.email,
            "student_number": student_number,
            "course_id": enrollment.course_id,
            "course_name": getattr(enrollment.course, "name", "") or "",
            "source_school_year": enrollment.school_year.code,
            "target_school_year": target_year.code,
            "source_class_group_id": enrollment.class_group_ref_id,
            "source_class_group": enrollment.class_group,
            "source_class_group_label": getattr(enrollment.class_group_ref, "label", "") if enrollment.class_group_ref_id else "",
            "source_turma_id": getattr(enrollment.class_group_ref, "turma_id", None) if enrollment.class_group_ref_id else None,
            "target_class_group_id": None,
            "target_class_group": "",
            "suggested_target_class_group_id": suggested_target_placement.id if suggested_target_placement else None,
            "suggested_target_class_group_label": (
                suggested_target_placement.label or suggested_target_placement.code
            ) if suggested_target_placement else "",
            "source_curricular_year": enrollment.curricular_year,
            "target_curricular_year": target_curricular_year,
            "final_curricular_year": self._final_curricular_year_for_course(enrollment.course),
            "suggested_action": suggested_action,
            "allowed_actions": self._allowed_actions(enrollment),
            "eligible": eligible,
            "reason": "Já existe matrícula no ano letivo de destino." if has_target and suggested_action != "complete" else "",
        }

    def get(self, request, *args, **kwargs):
        qs, _source_year, target_year = self._candidate_queryset(request)
        rows = [self._serialize_candidate(enrollment, target_year) for enrollment in qs]
        course_id = request.query_params.get("course_id") or request.data.get("course_id")
        source_class_groups_by_id = {}
        for row in rows:
            if not row["source_class_group_id"]:
                continue
            source_class_groups_by_id[row["source_class_group_id"]] = {
                "id": row["source_class_group_id"],
                "code": row["source_class_group"],
                "label": row.get("source_class_group_label") or row["source_class_group"],
                "curricular_year": row["source_curricular_year"],
            }
        source_class_groups = sorted(source_class_groups_by_id.values(), key=lambda item: item["code"])
        class_groups = sorted({row["source_class_group"] for row in rows if row["source_class_group"]})
        target_class_groups = list(
            ClassGroup.objects.filter(school_year=target_year, course_id=course_id, is_active=True)
            .order_by("curricular_year", "code")
            .values("id", "code", "label", "curricular_year")
        )
        return Response(
            {
                "count": len(rows),
                "eligible_count": sum(1 for row in rows if row["eligible"]),
                "class_groups": class_groups,
                "source_class_groups": source_class_groups,
                "target_class_groups": target_class_groups,
                "results": rows,
            }
        )

    def _transition_requests(self, request):
        decisions = request.data.get("decisions")
        if isinstance(decisions, list):
            normalized = []
            for item in decisions:
                if not isinstance(item, dict):
                    raise ValidationError({"decisions": "Lista de decisões inválida."})
                try:
                    previous_id = int(item.get("enrollment_id") or item.get("previous_enrollment_id"))
                except (TypeError, ValueError):
                    raise ValidationError({"decisions": "Cada decisão precisa de enrollment_id."})
                action = (item.get("action") or "").strip().lower()
                if action not in dict(StudentEnrollmentTransitionDecision.ACTION_CHOICES):
                    raise ValidationError({"decisions": "Ação de transição inválida."})
                normalized.append(
                    {
                        "previous_enrollment_id": previous_id,
                        "action": action,
                        "target_class_group_id": item.get("target_class_group_id"),
                        "note": (item.get("note") or "").strip(),
                    }
                )
            return normalized
        transitions = request.data.get("transitions")
        if isinstance(transitions, list):
            normalized = []
            for item in transitions:
                if not isinstance(item, dict):
                    raise ValidationError({"transitions": "Lista de transições inválida."})
                try:
                    previous_id = int(item.get("previous_enrollment_id"))
                except (TypeError, ValueError):
                    raise ValidationError({"transitions": "Cada transição precisa de previous_enrollment_id."})
                action = (item.get("action") or "").strip().lower()
                if action not in dict(StudentEnrollmentTransitionDecision.ACTION_CHOICES):
                    raise ValidationError({"transitions": "Ação de transição inválida."})
                normalized.append(
                    {
                        "previous_enrollment_id": previous_id,
                        "action": action,
                        "target_class_group_id": item.get("target_class_group_id") or request.data.get("target_class_group_id"),
                        "note": (item.get("note") or "").strip(),
                    }
                )
            return normalized
        requested_ids = request.data.get("previous_enrollment_ids") or []
        try:
            return [
                {
                    "previous_enrollment_id": int(value),
                    "action": StudentEnrollmentTransitionDecision.ACTION_PROGRESS,
                    "target_class_group_id": request.data.get("target_class_group_id"),
                    "note": "",
                }
                for value in requested_ids
            ]
        except (TypeError, ValueError):
            raise ValidationError({"previous_enrollment_ids": "Lista de matrículas inválida."})

    def _resolve_destination_class_group(self, *, target_year, course_id, target_curricular_year, target_class_group_id):
        if not target_class_group_id:
            exists = ClassGroup.objects.filter(
                school_year=target_year,
                course_id=course_id,
                curricular_year=target_curricular_year,
                is_active=True,
            ).exists()
            if exists:
                raise ValidationError({"target_class_group_id": "Selecione a turma destino."})
            raise ValidationError({"target_class_group_id": "Crie primeiro as turmas do ano letivo destino."})
        try:
            target_class_group_id = int(target_class_group_id)
        except (TypeError, ValueError):
            raise ValidationError({"target_class_group_id": "Selecione uma turma destino válida."})
        class_group = ClassGroup.objects.filter(pk=target_class_group_id, is_active=True).select_related("school_year", "course").first()
        if not class_group:
            raise ValidationError({"target_class_group_id": "Selecione uma turma destino válida."})
        if class_group.school_year_id != target_year.id:
            raise ValidationError({"target_class_group_id": "A turma destino pertence a outro ano letivo."})
        if class_group.course_id != course_id:
            raise ValidationError({"target_class_group_id": "A turma destino pertence a outro curso."})
        if class_group.curricular_year != target_curricular_year:
            raise ValidationError({"target_class_group_id": "A turma destino não corresponde ao ano de escolaridade destino."})
        return class_group

    def _sync_profile_if_current(self, request, enrollment):
        try:
            effective_year = get_effective_school_year(request)
        except (ValidationError, ActiveSchoolYearResolutionError):
            return
        if not effective_year or enrollment.school_year_id != effective_year.id:
            return
        profile = enrollment.student_profile
        profile.course = enrollment.course
        profile.curso = getattr(enrollment.course, "name", "") if enrollment.course else profile.curso
        profile.class_group = enrollment.class_group
        profile.ano = enrollment.curricular_year
        profile.school_year = enrollment.school_year.code
        profile.save(update_fields=["course", "curso", "class_group", "ano", "school_year"])

    def post(self, request, *args, **kwargs):
        user = request.user
        if not user.is_staff:
            acting_context = get_request_acting_context(request, user)
            if acting_context == DIRECTOR_CONTEXT:
                state = resolve_director_operational_state(user)
                if not state or not state.get("can_manage_assignments"):
                    raise PermissionDenied(
                        "Sem âmbito operacional para executar transições. Aguarda atribuição a curso/turma."
                    )
            elif acting_context != SUPER_DIRECTOR_CONTEXT:
                raise PermissionDenied("Sem permissões para executar transições.")
        qs, source_year, target_year = self._candidate_queryset(request)
        transition_requests = self._transition_requests(request)
        if not transition_requests:
            raise ValidationError({"transitions": "Selecione pelo menos um aluno para transição."})
        requested_by_id = {item["previous_enrollment_id"]: item for item in transition_requests}
        qs = qs.filter(id__in=requested_by_id.keys())

        from internships.models import InternshipAssignment, InternshipContinuationDecision

        created = []
        completed = []
        skipped = []
        handled_ids = set()
        with transaction.atomic():
            for previous in qs:
                handled_ids.add(previous.id)
                transition = requested_by_id[previous.id]
                action = transition["action"]
                if action not in self._allowed_actions(previous):
                    skipped.append({"previous_enrollment_id": previous.id, "action": action, "reason": "Ação não permitida para este ano de escolaridade."})
                    continue
                target_curricular_year = self._target_curricular_year_for_action(previous, action)
                next_enrollment = None
                target_class_group = None
                if action in self.ACTIONS_REQUIRING_TARGET:
                    if target_curricular_year not in SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES:
                        skipped.append({"previous_enrollment_id": previous.id, "action": action, "reason": "Ano de escolaridade de destino fora do âmbito SIGEE atual."})
                        continue
                    if getattr(previous, "has_target_enrollment", False):
                        skipped.append({"previous_enrollment_id": previous.id, "action": action, "reason": "Já existe matrícula no ano letivo de destino."})
                        continue
                    target_class_group = self._resolve_destination_class_group(
                        target_year=target_year,
                        course_id=previous.course_id,
                        target_curricular_year=target_curricular_year,
                        target_class_group_id=transition.get("target_class_group_id"),
                    )
                    if previous.class_group_ref_id and target_class_group.id == previous.class_group_ref_id:
                        skipped.append({"previous_enrollment_id": previous.id, "action": action, "reason": "A turma destino tem de pertencer ao ano letivo destino."})
                        continue
                    self._ensure_scope(
                        request,
                        target_year,
                        previous.course_id,
                        target_curricular_year,
                        "Sem permissões para criar matrícula no ano de escolaridade de destino.",
                    )
                    self._ensure_destination_class_group_scope(request, target_class_group)
                    next_enrollment = StudentEnrollment.objects.create(
                        student_profile=previous.student_profile,
                        school_year=target_year,
                        course=previous.course,
                        class_group=target_class_group.code,
                        class_group_ref=target_class_group,
                        curricular_year=target_curricular_year,
                        status=StudentEnrollment.STATUS_ENROLLED,
                    )
                    previous_assignment = (
                        InternshipAssignment.objects.filter(
                            enrollment=previous,
                            status__in=[
                                InternshipAssignment.STATUS_ACCEPTED,
                                InternshipAssignment.STATUS_INTERRUPTED,
                                InternshipAssignment.STATUS_CLOSED_EARLY,
                                InternshipAssignment.STATUS_COMPLETED,
                            ],
                        )
                        .order_by("-responded_at", "-proposed_at")
                        .first()
                    )
                    decision = None
                    if previous_assignment:
                        decision = InternshipContinuationDecision.objects.create(
                            previous_enrollment=previous,
                            next_enrollment=next_enrollment,
                            previous_assignment=previous_assignment,
                            status=InternshipContinuationDecision.STATUS_PENDING,
                            decision_note="Continuidade gerada pela transição anual em lote.",
                            created_by=request.user,
                        )
                    self._sync_profile_if_current(request, next_enrollment)
                    created.append(
                        {
                            "previous_enrollment_id": previous.id,
                            "action": action,
                            "next_enrollment": StudentEnrollmentSerializer(next_enrollment, context={"request": request}).data,
                            "continuation_decision_id": getattr(decision, "id", None),
                        }
                    )
                else:
                    completed.append({"previous_enrollment_id": previous.id, "action": action})

                previous_status = self.TERMINAL_STATUS_BY_ACTION.get(action, StudentEnrollment.STATUS_COMPLETED)
                update_fields = ["status", "updated_at"]
                previous.status = previous_status
                if previous_status == StudentEnrollment.STATUS_COMPLETED:
                    previous.completed_at = timezone.now()
                    update_fields.append("completed_at")
                elif previous_status == StudentEnrollment.STATUS_TRANSFERRED_OUT:
                    previous.dropped_out_at = timezone.now()
                    previous.dropout_reason = transition.get("note") or "Transferido para outra escola."
                    update_fields.extend(["dropped_out_at", "dropout_reason"])
                elif previous_status == StudentEnrollment.STATUS_NOT_ENROLLED_NEXT_YEAR:
                    previous.dropout_reason = transition.get("note") or "Não matriculado no ano letivo seguinte."
                    update_fields.append("dropout_reason")
                previous.save(update_fields=update_fields)
                StudentEnrollmentTransitionDecision.objects.create(
                    source_enrollment=previous,
                    target_enrollment=next_enrollment,
                    source_school_year=source_year,
                    target_school_year=target_year if next_enrollment else None,
                    action=action,
                    source_class_group=previous.class_group_ref,
                    target_class_group=target_class_group,
                    decided_by=request.user,
                    note=transition.get("note") or "",
                    metadata={
                        "source_curricular_year": previous.curricular_year,
                        "target_curricular_year": target_curricular_year,
                    },
                )

        for missing_id in set(requested_by_id) - handled_ids:
            skipped.append({"previous_enrollment_id": missing_id, "reason": "Matrícula fora dos filtros selecionados ou fora do âmbito."})

        domain_audit.log(
            "student_enrollment_bulk_transition",
            actor=request.user,
            school_year=target_year,
            metadata={
                "source_school_year": source_year.code,
                "target_school_year": target_year.code,
                "created_count": len(created),
                "completed_count": len(completed),
                "skipped_count": len(skipped),
            },
        )
        return Response(
            {
                "created_count": len(created),
                "completed_count": len(completed),
                "skipped_count": len(skipped),
                "created": created,
                "completed": completed,
                "skipped": skipped,
            }
        )


def _student_profile_label(profile):
    user = profile.user
    details = _student_details_for_profile(profile)
    raw_name = (getattr(details, "full_name", "") or user.get_full_name() or "").strip()
    process_number = getattr(details, "student_number", "") or getattr(profile, "student_number", "")
    return normalize_student_display_name(raw_name, email=user.email, process_number=process_number) or user.email


def _date_iso(value):
    return value.isoformat() if value else None


def _student_details_for_profile(profile):
    try:
        return profile.details
    except StudentDetails.DoesNotExist:
        return None


def _latest_enrollment_for_profile(profile):
    return (
        profile.enrollments.select_related("school_year", "course", "class_group_ref")
        .order_by("-school_year__starts_on", "-school_year__ends_on", "-created_at", "-id")
        .first()
    )


def _assignment_document_summary(assignment):
    qs = assignment.documents.all()
    return {
        "total": qs.count(),
        "uploaded": qs.filter(status=AssignmentDocument.Status.UPLOADED).count(),
        "validated": qs.filter(status=AssignmentDocument.Status.VALIDATED).count(),
        "rejected": qs.filter(status=AssignmentDocument.Status.REJECTED).count(),
        "items": [
            {
                "id": document.id,
                "name": document.name,
                "status": document.status,
                "uploaded_at": document.uploaded_at.isoformat() if document.uploaded_at else None,
                "reviewed_at": document.reviewed_at.isoformat() if document.reviewed_at else None,
                "file_url": document.file.url if getattr(document, "file", None) else "",
            }
            for document in qs.select_related("template").order_by("-uploaded_at", "-id")
        ],
    }


def _assignment_final_evaluation_summary(assignment):
    try:
        evaluation = assignment.final_evaluation
    except Exception:
        evaluation = None
    if not evaluation:
        return {
            "available": False,
            "status": "",
            "final_grade": None,
            "finalized_at": None,
            "pdf_url": "",
        }
    return {
        "available": True,
        "status": evaluation.status,
        "final_grade": str(evaluation.final_grade) if evaluation.final_grade is not None else None,
        "finalized_at": evaluation.finalized_at.isoformat() if evaluation.finalized_at else None,
        "pdf_url": f"/api/assignments/{assignment.id}/final-evaluation.pdf",
    }


def _assignment_final_daily_log_map_summary(assignment):
    document = (
        assignment.generated_documents.filter(
            document_type=GeneratedAssignmentDocument.DocumentType.FINAL_DAILY_LOG_MAP,
            is_current=True,
        )
        .order_by("-generated_at", "-id")
        .first()
    )
    return {
        "available": bool(document),
        "generated_at": document.generated_at.isoformat() if document else None,
        "pdf_url": f"/api/assignments/{assignment.id}/final-daily-log-map.pdf" if document else "",
    }


def _assignment_history_payload(assignment):
    internship = assignment.internship
    company = internship.company
    progress = assignment_progress_snapshot(assignment)
    return {
        "id": str(assignment.id),
        "status": assignment.status,
        "proposed_at": assignment.proposed_at.isoformat() if assignment.proposed_at else None,
        "responded_at": assignment.responded_at.isoformat() if assignment.responded_at else None,
        "closed_early_at": assignment.closed_early_at.isoformat() if assignment.closed_early_at else None,
        "internship": {
            "id": str(internship.id),
            "title": internship.title,
            "status": internship.status,
            "start_date": _date_iso(internship.final_start_date or internship.start_date),
            "end_date": _date_iso(internship.final_end_date or internship.end_date),
            "required_minutes": internship.required_total_minutes,
        },
        "company": {
            "id": company.id,
            "name": getattr(company, "trade_name", "") or getattr(company, "legal_name", "") or str(company),
        },
        "progress": progress,
        "documents": _assignment_document_summary(assignment),
        "final_evaluation": _assignment_final_evaluation_summary(assignment),
        "final_daily_log_map": _assignment_final_daily_log_map_summary(assignment),
    }


def _transition_decision_payload(decision):
    return {
        "id": decision.id,
        "action": decision.action,
        "decided_at": decision.decided_at.isoformat() if decision.decided_at else None,
        "note": decision.note,
        "source_enrollment_id": decision.source_enrollment_id,
        "target_enrollment_id": decision.target_enrollment_id,
        "source_school_year": decision.source_school_year.code if decision.source_school_year_id else "",
        "target_school_year": decision.target_school_year.code if decision.target_school_year_id else "",
        "source_class_group": decision.source_class_group.code if decision.source_class_group_id else "",
        "target_class_group": decision.target_class_group.code if decision.target_class_group_id else "",
        "decided_by": (
            {
                "id": decision.decided_by_id,
                "email": decision.decided_by.email,
                "full_name": (decision.decided_by.get_full_name() or "").strip() or decision.decided_by.email,
            }
            if decision.decided_by_id
            else None
        ),
    }


def _enrollment_history_payload(enrollment):
    assignments = (
        enrollment.assignments.select_related("internship", "internship__company", "enrollment")
        .prefetch_related("documents", "generated_documents")
        .order_by("-proposed_at")
    )
    decisions = (
        StudentEnrollmentTransitionDecision.objects.filter(Q(source_enrollment=enrollment) | Q(target_enrollment=enrollment))
        .select_related("source_school_year", "target_school_year", "source_class_group", "target_class_group", "decided_by")
        .order_by("-decided_at", "-id")
    )
    return {
        "id": enrollment.id,
        "school_year": enrollment.school_year.code if enrollment.school_year_id else "",
        "school_year_id": enrollment.school_year_id,
        "course": {
            "id": enrollment.course_id,
            "name": enrollment.course.name if enrollment.course_id else "",
            "code": enrollment.course.code if enrollment.course_id else "",
        },
        "curricular_year": enrollment.curricular_year,
        "class_group": enrollment.class_group_ref.code if enrollment.class_group_ref_id else enrollment.class_group,
        "class_group_label": enrollment.class_group_ref.label if enrollment.class_group_ref_id else enrollment.class_group,
        "status": enrollment.status,
        "enrolled_at": enrollment.enrolled_at.isoformat() if enrollment.enrolled_at else None,
        "completed_at": enrollment.completed_at.isoformat() if enrollment.completed_at else None,
        "created_at": enrollment.created_at.isoformat() if enrollment.created_at else None,
        "updated_at": enrollment.updated_at.isoformat() if enrollment.updated_at else None,
        "internship_assignments": [_assignment_history_payload(assignment) for assignment in assignments],
        "transition_decisions": [_transition_decision_payload(decision) for decision in decisions],
    }


def _student_history_detail_payload(profile):
    details = _student_details_for_profile(profile)
    enrollments = (
        profile.enrollments.select_related("school_year", "course", "class_group_ref")
        .order_by("-school_year__starts_on", "-school_year__ends_on", "-created_at", "-id")
    )
    latest = enrollments.first()
    return {
        "id": profile.id,
        "student": {
            "id": profile.id,
            "user_id": profile.user_id,
            "name": _student_profile_label(profile),
            "email": profile.user.email,
            "student_number": profile.student_number or getattr(details, "student_number", ""),
            "nif": getattr(details, "nif", ""),
            "phone": profile.telefone or getattr(details, "telefone", ""),
        },
        "latest": {
            "course_name": latest.course.name if latest and latest.course_id else profile.curso,
            "course_code": latest.course.code if latest and latest.course_id else "",
            "school_year": latest.school_year.code if latest and latest.school_year_id else profile.school_year,
            "status": latest.status if latest else "",
        },
        "enrollments": [_enrollment_history_payload(enrollment) for enrollment in enrollments],
        "generated_at": timezone.now().isoformat(),
    }


class SuperDirectorStudentHistoryListView(APIView):
    permission_classes = [IsAuthenticated, IsSuperDirector]
    pagination_class = DefaultPagination

    def get_queryset(self, request):
        queryset = StudentProfile.objects.select_related("user", "course").prefetch_related(
            "enrollments__school_year",
            "enrollments__course",
            "enrollments__class_group_ref",
        )
        search = (request.query_params.get("search") or "").strip()
        if search:
            queryset = queryset.filter(
                Q(user__first_name__icontains=search)
                | Q(user__last_name__icontains=search)
                | Q(user__email__icontains=search)
                | Q(student_number__icontains=search)
                | Q(details__student_number__icontains=search)
                | Q(details__nif__icontains=search)
            )
        return queryset.distinct().order_by("user__last_name", "user__first_name", "user__email", "id")

    def serialize_item(self, profile):
        details = _student_details_for_profile(profile)
        latest = _latest_enrollment_for_profile(profile)
        return {
            "id": profile.id,
            "name": _student_profile_label(profile),
            "student_number": profile.student_number or getattr(details, "student_number", ""),
            "email": profile.user.email,
            "nif": getattr(details, "nif", ""),
            "latest_course": latest.course.name if latest and latest.course_id else profile.curso,
            "latest_course_code": latest.course.code if latest and latest.course_id else "",
            "latest_school_year": latest.school_year.code if latest and latest.school_year_id else profile.school_year,
            "latest_status": latest.status if latest else "",
        }

    def get(self, request):
        queryset = self.get_queryset(request)
        paginator = self.pagination_class()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response([self.serialize_item(profile) for profile in page])


class SuperDirectorStudentHistoryDetailView(APIView):
    permission_classes = [IsAuthenticated, IsSuperDirector]

    def get_object(self, student_profile_id):
        return get_object_or_404(StudentProfile.objects.select_related("user", "course"), pk=student_profile_id)

    def get(self, request, student_profile_id):
        return Response(_student_history_detail_payload(self.get_object(student_profile_id)))


class SuperDirectorStudentHistoryPdfView(APIView):
    permission_classes = [IsAuthenticated, IsSuperDirector]

    def get_object(self, student_profile_id):
        return get_object_or_404(StudentProfile.objects.select_related("user", "course"), pk=student_profile_id)

    def get(self, request, student_profile_id):
        profile = self.get_object(student_profile_id)
        payload = _student_history_detail_payload(profile)
        student = payload["student"]
        lines = [
            "Relatório Histórico do Aluno",
            f"Aluno: {student['name']}",
            f"Email: {student['email']}",
            f"N.º de processo: {student['student_number'] or '-'}",
            f"NIF: {student['nif'] or '-'}",
            f"Gerado por: {(request.user.get_full_name() or '').strip() or request.user.email}",
            f"Gerado em: {_format_pdf_datetime(timezone.now())}",
            "",
            "Percurso académico",
        ]
        for enrollment in payload["enrollments"]:
            course = enrollment["course"]
            lines.extend(
                [
                    "",
                    f"Ano letivo: {enrollment['school_year']}",
                    f"Curso: {course.get('name') or '-'}",
                    f"Ano de escolaridade: {enrollment['curricular_year'] or '-'}",
                    f"Turma: {enrollment['class_group_label'] or enrollment['class_group'] or '-'}",
                    f"Estado da matrícula: {enrollment['status']}",
                ]
            )
            for assignment in enrollment["internship_assignments"]:
                internship = assignment["internship"]
                company = assignment["company"]
                progress = assignment["progress"]
                evaluation = assignment["final_evaluation"]
                final_map = assignment["final_daily_log_map"]
                documents = assignment["documents"]
                lines.extend(
                    [
                        f"  Estágio: {internship['title']}",
                        f"  Empresa: {company['name']}",
                        f"  Estado do estágio: {assignment['status']}",
                        f"  Progresso: {progress['approved_minutes']} min aprovados de {progress['required_minutes']} min",
                        f"  Avaliação final: {evaluation['status'] or 'Indisponível'}"
                        + (f" | Nota: {evaluation['final_grade']}" if evaluation["final_grade"] is not None else ""),
                        f"  Mapa Final dos Sumários: {'Disponível' if final_map['available'] else 'Indisponível'}",
                        f"  Documentos: {documents['total']} total, {documents['validated']} validados, {documents['rejected']} rejeitados",
                    ]
                )
            if enrollment["transition_decisions"]:
                lines.append("  Transferências/Transições:")
                for decision in enrollment["transition_decisions"]:
                    lines.append(
                        f"  - {decision['action']} em {decision['decided_at'] or '-'}: "
                        f"{decision['source_school_year']} -> {decision['target_school_year'] or '-'}"
                    )
        pdf_bytes = _render_simple_pdf(lines)
        response = HttpResponse(pdf_bytes, content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="historico_academico_{profile.id}.pdf"'
        return response


class StudentEnrollmentDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def _get_object(self, request, enrollment_id):
        queryset = StudentEnrollment.objects.select_related(
            "student_profile",
            "student_profile__user",
            "school_year",
            "course",
            "previous_course",
            "changed_course_by",
        )
        queryset = apply_school_year_scope(queryset, "school_year", request)
        enrollment = get_object_or_404(
            queryset,
            pk=enrollment_id,
        )
        if request.user.is_staff:
            return enrollment
        if get_request_acting_context(request, request.user) != SUPER_DIRECTOR_CONTEXT:
            raise PermissionDenied("Not allowed.")
        if not policy.can_manage_course(
            request.user,
            enrollment.course_id,
            school_year=enrollment.school_year.code,
            request=request,
        ):
            raise PermissionDenied("Sem permissões para esta matrícula.")
        return enrollment

    def _sync_profile_compatibility(self, request, enrollment):
        try:
            effective_year = get_effective_school_year(request)
        except (ValidationError, ActiveSchoolYearResolutionError):
            return
        if not effective_year or enrollment.school_year_id != effective_year.id:
            return
        profile = enrollment.student_profile
        dirty_fields = []
        if profile.course_id != enrollment.course_id:
            profile.course = enrollment.course
            dirty_fields.append("course")
        course_name = getattr(enrollment.course, "name", "") if enrollment.course else ""
        if course_name and profile.curso != course_name:
            profile.curso = course_name
            dirty_fields.append("curso")
        if profile.class_group != enrollment.class_group:
            profile.class_group = enrollment.class_group
            dirty_fields.append("class_group")
        if profile.ano != enrollment.curricular_year:
            profile.ano = enrollment.curricular_year
            dirty_fields.append("ano")
        if profile.school_year != enrollment.school_year.code:
            profile.school_year = enrollment.school_year.code
            dirty_fields.append("school_year")
        if dirty_fields:
            profile.save(update_fields=dirty_fields)

    def get(self, request, enrollment_id):
        enrollment = self._get_object(request, enrollment_id)
        return Response(StudentEnrollmentSerializer(enrollment, context={"request": request}).data)

    def patch(self, request, enrollment_id):
        enrollment = self._get_object(request, enrollment_id)
        serializer = StudentEnrollmentWriteSerializer(
            enrollment,
            data=request.data,
            partial=True,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        updated = serializer.save()
        self._sync_profile_compatibility(request, updated)
        domain_audit.log(
            "student_enrollment_updated",
            actor=request.user,
            entity=updated,
            school_year=updated.school_year,
            course=updated.course,
            metadata={
                "student_id": updated.student_profile.user_id,
                "enrollment_id": updated.id,
                "status": updated.status,
            },
        )
        return Response(StudentEnrollmentSerializer(updated, context={"request": request}).data)


class StudentEnrollmentCurrentView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        profile = getattr(user, "student_profile", None)
        if user.role != "student" or not profile:
            raise PermissionDenied("Not allowed.")
        year = get_effective_school_year(request)
        enrollment = StudentEnrollment.objects.filter(
            student_profile=profile,
            school_year=year,
        ).select_related(
            "student_profile",
            "student_profile__user",
            "school_year",
            "course",
            "previous_course",
            "changed_course_by",
        ).first()
        if not enrollment:
            return Response(status=status.HTTP_204_NO_CONTENT)
        return Response(StudentEnrollmentSerializer(enrollment).data)


class DirectorCoursesManageView(APIView):
    permission_classes = [IsAuthenticated, IsSuperDirector]

    def _resolve_target_school_year(self, request):
        return get_effective_school_year(request)

    def _get_director(self, request, director_id):
        qs = DirectorProfile.objects.all()
        return get_object_or_404(qs, pk=director_id)

    def get(self, request, director_id):
        # Legacy compatibility path. Super-director annual management should
        # now happen through OperationalGroup membership/course assignment.
        director = self._get_director(request, director_id)
        target_year = self._resolve_target_school_year(request)
        links = (
            DirectorCourse.objects.filter(director=director, school_year=target_year)
            .select_related("course")
            .order_by("course__name")
        )
        data = [
            {
                "id": link.course_id,
                "name": link.course.name,
                "code": link.course.code,
                "is_active": link.is_active,
            }
            for link in links
        ]
        return Response(data)

    def put(self, request, director_id):
        return self._update_courses(request, director_id, replace=True)

    def patch(self, request, director_id):
        return self._update_courses(request, director_id, replace=False)

    def _update_courses(self, request, director_id, replace):
        director = self._get_director(request, director_id)
        if not director.is_active:
            return Response(
                {"detail": "Não é possível alterar cursos de um Diretor inativo."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        target_year = self._resolve_target_school_year(request)
        payload_director_id = request.data.get("director_id")
        if payload_director_id not in {None, ""}:
            try:
                payload_director_id = int(payload_director_id)
            except (TypeError, ValueError):
                return Response(
                    {"director_id": "O Diretor da atribuição não pode ser alterado neste formulário."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if payload_director_id != director.id:
                return Response(
                    {"director_id": "O Diretor da atribuição não pode ser alterado neste formulário."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        payload = request.data.get("courses")
        if not isinstance(payload, list):
            return Response({"detail": "Lista de cursos inválida."}, status=status.HTTP_400_BAD_REQUEST)

        errors = {}
        updates = []
        course_ids = []
        for idx, entry in enumerate(payload):
            entry = entry or {}
            course_id = entry.get("course_id") or entry.get("id")
            if not course_id:
                errors[str(idx)] = "course_id obrigatório."
                continue
            try:
                course_id = int(course_id)
            except (TypeError, ValueError):
                errors[str(idx)] = "course_id inválido."
                continue
            course = Course.objects.filter(id=course_id).first()
            if not course:
                errors[str(idx)] = "Curso inexistente."
                continue
            if (
                not request.user.is_staff
                and getattr(request.user, "role", None) != "super_director"
                and not policy.can_manage_course(
                request.user,
                course_id,
                school_year=target_year.code,
                request=request,
                )
            ):
                errors[str(idx)] = "Curso fora do âmbito do super diretor."
                continue
            updates.append({"course": course, "is_active": bool(entry.get("is_active", True))})
            course_ids.append(course_id)

        if errors:
            return Response({"detail": "Erro na lista de cursos.", "errors": errors}, status=status.HTTP_400_BAD_REQUEST)

        desired_course_ids = set(course_ids)
        if replace:
            active_links_to_remove = DirectorCourse.objects.filter(
                director=director,
                school_year=target_year,
                is_active=True,
            ).exclude(course_id__in=desired_course_ids)
            blocked_removals = {}
            for link in active_links_to_remove.select_related("course"):
                has_active_class_group_scope = OperationalGroupCourseDirectorAssignment.objects.filter(
                    director=director.user,
                    class_group__school_year=target_year,
                    group_course__course=link.course,
                    is_active=True,
                    status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
                    class_group__isnull=False,
                ).exists()
                if has_active_class_group_scope:
                    blocked_removals[str(link.course_id)] = (
                        "Não é possível remover este curso porque o Diretor ainda tem turmas ativas atribuídas "
                        "neste curso. Substitua ou termine primeiro o âmbito operacional nas turmas associadas."
                    )
            if blocked_removals:
                return Response({"course_ids": blocked_removals}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            for item in updates:
                DirectorCourse.objects.update_or_create(
                    director=director,
                    course=item["course"],
                    school_year=target_year,
                    defaults={"is_active": item["is_active"]},
                )
            if replace:
                DirectorCourse.objects.filter(
                    director=director,
                    school_year=target_year,
                ).exclude(course_id__in=desired_course_ids).delete()

        links = (
            DirectorCourse.objects.filter(director=director, school_year=target_year, is_active=True)
            .select_related("course")
            .order_by("course__name")
        )
        data = [
            {
                "id": link.course_id,
                "name": link.course.name,
                "code": link.course.code,
                "is_active": link.is_active,
            }
            for link in links
        ]
        return Response(data)


class DirectorLifecycleView(APIView):
    permission_classes = [IsAuthenticated, IsSuperDirector]

    def _get_director(self, request, director_id):
        qs = DirectorProfile.objects.select_related("user")
        if not request.user.is_staff:
            director_user_ids = get_super_director_director_user_ids(request.user)
            if not director_user_ids:
                raise Http404
            qs = qs.filter(user_id__in=director_user_ids)
        return get_object_or_404(qs, pk=director_id)

    def post(self, request, director_id, action):
        director = self._get_director(request, director_id)
        if action == "deactivate":
            return self._deactivate(request, director)
        if action == "reactivate":
            return self._reactivate(request, director)
        raise Http404

    def _active_class_group_assignments(self, director):
        return OperationalGroupCourseDirectorAssignment.objects.filter(
            director=director.user,
            is_active=True,
            status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
            class_group__isnull=False,
        )

    def _deactivate(self, request, director):
        confirmation_email = (request.data.get("confirmation_email") or "").strip().lower()
        director_email = (director.user.email or "").strip().lower()
        if not confirmation_email or confirmation_email != director_email:
            return Response(
                {"confirmation_email": "Escreva o email institucional do Diretor para confirmar."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if self._active_class_group_assignments(director).exists():
            return Response(
                {
                    "detail": (
                        "Não é possível desativar este Diretor porque ainda tem turmas ativas atribuídas. "
                        "Substitua ou termine primeiro o âmbito operacional nas turmas associadas."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        now = timezone.now()
        reason = (request.data.get("reason") or "").strip()
        note = (request.data.get("note") or "").strip()
        with transaction.atomic():
            DirectorCourse.objects.filter(director=director, is_active=True).update(is_active=False)
            SchoolResponsibility.objects.filter(
                user=director.user,
                responsibility=SchoolResponsibility.RESPONSIBILITY_DIRECTOR,
                is_active=True,
            ).update(is_active=False)
            director.is_active = False
            director.deactivated_at = now
            director.deactivated_by = request.user
            director.deactivation_reason = reason
            director.deactivation_note = note
            director.save(
                update_fields=[
                    "is_active",
                    "deactivated_at",
                    "deactivated_by",
                    "deactivation_reason",
                    "deactivation_note",
                ]
            )
            director.user.is_active = False
            director.user.save(update_fields=["is_active"])
        return Response(DirectorSummarySerializer(director, context={"request": request}).data)

    def _reactivate(self, request, director):
        with transaction.atomic():
            director.is_active = True
            director.deactivated_at = None
            director.deactivated_by = None
            director.deactivation_reason = ""
            director.deactivation_note = ""
            director.save(
                update_fields=[
                    "is_active",
                    "deactivated_at",
                    "deactivated_by",
                    "deactivation_reason",
                    "deactivation_note",
                ]
            )
            director.user.is_active = True
            director.user.save(update_fields=["is_active"])
        return Response(DirectorSummarySerializer(director, context={"request": request}).data)


class CourseViewSet(viewsets.ModelViewSet):
    serializer_class = CourseSerializer
    permission_classes = [IsAuthenticated, IsDirectorOrAdmin]
    queryset = Course.objects.all()

    def get_queryset(self):
        qs = self.queryset
        managed = (self.request.query_params.get("managed") or "").strip().lower()
        if managed in {"1", "true", "yes"}:
            target_year = None
            try:
                target_year = get_effective_school_year(self.request)
            except Exception:
                target_year = None
            course_ids = policy.director_course_ids(
                self.request.user,
                school_year=getattr(target_year, "code", None),
                request=self.request,
            )
            if course_ids is not None:
                if not course_ids:
                    return qs.none()
                qs = qs.filter(id__in=course_ids)
        active = (self.request.query_params.get("active") or "").strip().lower()
        if active in {"1", "true", "yes"}:
            qs = qs.filter(active=True)
        elif active in {"0", "false", "no"}:
            qs = qs.filter(active=False)
        search = (self.request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(Q(name__icontains=search) | Q(code__icontains=search))
        return qs.order_by("name")

    def _get_policy_course(self, request, pk=None):
        course = get_object_or_404(Course.objects.all(), pk=pk or self.kwargs.get("pk"))
        target_year = get_effective_school_year(request)
        if not request.user.is_staff and not policy.can_manage_course(
            request.user,
            course.id,
            school_year=target_year.code,
            request=request,
        ):
            raise Http404
        return course, target_year


    @action(detail=True, methods=["get", "put", "delete"], url_path="final-evaluation-policy")
    def final_evaluation_policy(self, request, pk=None):
        if not IsSuperDirector().has_permission(request, self):
            raise PermissionDenied("Not allowed.")

        course, target_year = self._get_policy_course(request, pk=pk)

        if request.method == "GET":
            policy_obj = get_active_final_evaluation_policy(course=course, school_year=target_year)
            if policy_obj is None:
                return Response(None)
            return Response(FinalEvaluationPolicySerializer(policy_obj, context={"request": request}).data)

        if request.method == "DELETE":
            policy_obj = deactivate_final_evaluation_policy(
                course=course,
                school_year=target_year,
                actor=request.user,
            )
            return Response(FinalEvaluationPolicySerializer(policy_obj, context={"request": request}).data)

        serializer = FinalEvaluationPolicyWriteSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        policy_obj = upsert_final_evaluation_policy(
            course=course,
            school_year=target_year,
            data=serializer.validated_data,
            actor=request.user,
        )
        return Response(FinalEvaluationPolicySerializer(policy_obj, context={"request": request}).data)


class IsSuperDirectorForClassGroup(IsSuperDirector):
    message = "Apenas o Super Diretor pode gerir turmas."


TURMA_ACTIVE_ASSIGNMENT_STATUSES = (
    InternshipAssignment.STATUS_PROPOSED,
    InternshipAssignment.STATUS_ACCEPTED,
    InternshipAssignment.STATUS_INTERRUPTION_REQUESTED,
)


def _parse_bool_value(value):
    if isinstance(value, bool):
        return value
    if value is None:
        return None
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"1", "true", "yes", "sim"}:
            return True
        if normalized in {"0", "false", "no", "não", "nao"}:
            return False
    return bool(value)


def _turma_active_year_class_groups(turma, school_year):
    return ClassGroup.objects.filter(turma=turma, school_year=school_year)


def _turma_deactivation_blocker(turma):
    try:
        active_school_year = get_active_school_year()
    except ActiveSchoolYearResolutionError as exc:
        return str(exc)

    class_groups = _turma_active_year_class_groups(turma, active_school_year)
    if not class_groups.exists():
        return None

    if StudentEnrollment.objects.filter(
        class_group_ref__in=class_groups,
        school_year=active_school_year,
        status=StudentEnrollment.STATUS_ENROLLED,
    ).exists():
        return "Não é possível desativar esta turma porque existem alunos associados no ano letivo ativo."

    if InternshipAssignment.objects.filter(
        enrollment__class_group_ref__in=class_groups,
        enrollment__school_year=active_school_year,
        status__in=TURMA_ACTIVE_ASSIGNMENT_STATUSES,
    ).exists():
        return "Não é possível desativar esta turma porque existem estágios/colocações associados no ano letivo ativo."

    if Internship.objects.filter(
        school_year=active_school_year,
        course=turma.course,
        status__in=(Internship.STATUS_APPROVED, Internship.STATUS_ACTIVE),
        assignments__enrollment__class_group_ref__in=class_groups,
    ).exists():
        return "Não é possível desativar esta turma porque existem estágios/colocações associados no ano letivo ativo."

    if OperationalGroupCourseDirectorAssignment.objects.filter(
        class_group__in=class_groups,
        is_active=True,
        status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
    ).exists():
        return (
            "Não é possível desativar esta turma porque existe um Diretor ativo atribuído. "
            "Remova ou substitua primeiro o Diretor da turma."
        )

    return None


def _turma_has_any_dependency(turma):
    return (
        ClassGroup.objects.filter(turma=turma).exists()
        or StudentEnrollment.objects.filter(class_group_ref__turma=turma).exists()
        or InternshipAssignment.objects.filter(enrollment__class_group_ref__turma=turma).exists()
        or OperationalGroupCourseDirectorAssignment.objects.filter(class_group__turma=turma).exists()
    )


class ClassGroupListCreateView(ListCreateAPIView):
    serializer_class = ClassGroupSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = DefaultPagination

    def get_permissions(self):
        if self.request.method == "POST":
            return [IsAuthenticated(), IsSuperDirectorForClassGroup()]
        return [IsAuthenticated()]

    def _is_super_director_context(self):
        user = self.request.user
        if user.is_staff:
            return True
        return get_request_acting_context(self.request, user) == SUPER_DIRECTOR_CONTEXT

    def get_queryset(self):
        qs = ClassGroup.objects.select_related("school_year", "course", "turma").order_by(
            "school_year__starts_on",
            "course__name",
            "curricular_year",
            "code",
        )
        user = self.request.user
        is_super_director = self._is_super_director_context()
        if not policy.can_view_all_courses(user):
            try:
                target_year = get_effective_school_year(self.request)
                acting_context = get_request_acting_context(self.request, user)
                scope_entries = get_course_scope_entries_for_context(
                    user,
                    acting_context,
                    school_year=target_year.code,
                )
            except Exception:
                scope_entries = []
            if not scope_entries:
                return qs.none()
            allowed_class_group_ids = set()
            unrestricted_course_ids = set()
            for entry in scope_entries:
                class_group_ids_for_entry = entry.get("class_group_ids")
                if class_group_ids_for_entry is None:
                    unrestricted_course_ids.add(entry["course_id"])
                else:
                    allowed_class_group_ids.update(class_group_ids_for_entry)
            if not allowed_class_group_ids and not unrestricted_course_ids:
                return qs.none()
            scope_filter = Q()
            if unrestricted_course_ids:
                scope_filter |= Q(course_id__in=unrestricted_course_ids)
            if allowed_class_group_ids:
                scope_filter |= Q(id__in=allowed_class_group_ids)
            qs = qs.filter(scope_filter)
        school_year = (self.request.query_params.get("school_year") or "").strip()
        if school_year:
            qs = qs.filter(school_year__code=school_year)
        school_year_id = (self.request.query_params.get("school_year_id") or "").strip()
        if school_year_id:
            qs = qs.filter(school_year_id=school_year_id)
        course_id = (self.request.query_params.get("course_id") or self.request.query_params.get("course") or "").strip()
        if course_id:
            qs = qs.filter(course_id=course_id)
        curricular_year = (self.request.query_params.get("curricular_year") or "").strip()
        if curricular_year:
            qs = qs.filter(curricular_year=curricular_year)
        turma_id = (self.request.query_params.get("turma_id") or self.request.query_params.get("turma") or "").strip()
        if turma_id:
            qs = qs.filter(turma_id=turma_id)
        active = (self.request.query_params.get("active") or "").strip().lower()
        if not is_super_director:
            if active in {"0", "false", "no"}:
                return qs.none()
            qs = qs.filter(is_active=True)
        elif active in {"1", "true", "yes"}:
            qs = qs.filter(is_active=True)
        elif active in {"0", "false", "no"}:
            qs = qs.filter(is_active=False)
        search = (self.request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(code__icontains=search)
                | Q(label__icontains=search)
                | Q(course__name__icontains=search)
                | Q(course__code__icontains=search)
            )
        return qs


class ClassGroupDetailView(RetrieveUpdateAPIView):
    serializer_class = ClassGroupSerializer
    permission_classes = [IsAuthenticated, IsSuperDirectorForClassGroup]
    lookup_url_kwarg = "class_group_id"
    queryset = ClassGroup.objects.select_related("school_year", "course", "turma")


class TurmaListCreateView(ListCreateAPIView):
    """List/create permanent Turma identities (Super Director only)."""

    serializer_class = TurmaSerializer
    permission_classes = [IsAuthenticated, IsSuperDirector]
    pagination_class = DefaultPagination

    def get_queryset(self):
        latest_year = (
            ClassGroup.objects
            .filter(turma=OuterRef("pk"))
            .order_by("-school_year__starts_on")
            .values("school_year__code")[:1]
        )
        qs = (
            Turma.objects
            .select_related("course")
            .annotate(
                _occurrence_count=Count("occurrences", distinct=True),
                _last_school_year_code=Subquery(latest_year),
            )
            .order_by("course__name", "code")
        )
        course_id = (self.request.query_params.get("course_id") or self.request.query_params.get("course") or "").strip()
        if course_id:
            qs = qs.filter(course_id=course_id)
        active = (self.request.query_params.get("active") or "").strip().lower()
        if active in {"1", "true", "yes"}:
            qs = qs.filter(is_active=True)
        elif active in {"0", "false", "no"}:
            qs = qs.filter(is_active=False)
        search = (self.request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(code__icontains=search)
                | Q(label__icontains=search)
                | Q(course__name__icontains=search)
                | Q(course__code__icontains=search)
            )
        return qs


class TurmaDetailView(RetrieveUpdateDestroyAPIView):
    serializer_class = TurmaSerializer
    permission_classes = [IsAuthenticated, IsSuperDirector]
    lookup_url_kwarg = "turma_id"
    queryset = Turma.objects.select_related("course")

    def update(self, request, *args, **kwargs):
        turma = self.get_object()
        requested_active = _parse_bool_value(request.data.get("is_active")) if "is_active" in request.data else None
        if turma.is_active and requested_active is False:
            blocker = _turma_deactivation_blocker(turma)
            if blocker:
                return Response({"detail": blocker}, status=status.HTTP_409_CONFLICT)
        return super().update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        turma = self.get_object()
        if _turma_has_any_dependency(turma):
            return Response(
                {
                    "detail": (
                        "Esta Turma já tem histórico ou dependências operacionais e não pode ser eliminada definitivamente. "
                        "Desative a Turma se já não deve ser usada em novas colocações, desde que não tenha uso ativo."
                    )
                },
                status=status.HTTP_409_CONFLICT,
            )
        turma.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class TurmaHistoryView(APIView):
    """Read-only annual occurrences (`ClassGroup` rows) of a permanent Turma."""

    permission_classes = [IsAuthenticated, IsSuperDirector]

    def get(self, request, turma_id):
        turma = Turma.objects.select_related("course").filter(pk=turma_id).first()
        if not turma:
            raise NotFound("Turma não encontrada.")
        occurrences = (
            ClassGroup.objects
            .filter(turma=turma)
            .select_related("school_year", "course")
            .order_by("school_year__starts_on")
        )
        return Response(
            {
                "turma": TurmaSerializer(turma, context={"request": request}).data,
                "occurrences": TurmaOccurrenceSerializer(occurrences, many=True).data,
            }
        )


class PlacementPreparationView(APIView):
    """Suggest annual placements for a target SchoolYear from a source SchoolYear.

    Suggestions are based on Turma identity continuity: each active Turma in the
    source year is suggested at ``curricular_year + 1`` in the target year.
    Suggestions never auto-confirm. The Super Director chooses which to accept,
    edit, skip, or augment with split/merge/new placements.
    """

    permission_classes = [IsAuthenticated, IsSuperDirector]

    def _resolve_year(self, value, *, field):
        if not value:
            raise ValidationError({field: "Selecione o ano letivo."})
        try:
            if str(value).isdigit():
                return SchoolYear.objects.get(pk=int(value))
            return SchoolYear.objects.get(code=value)
        except SchoolYear.DoesNotExist:
            raise ValidationError({field: "Ano letivo inválido."})

    def _final_curricular_year(self, course):
        configured = max(1, int(getattr(course, "final_curricular_year", None) or 3))
        return min(configured, max(SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES))

    def _display_year(self, curricular_year):
        # Mirror ``ClassGroup._display_curricular_year``: 1/2/3 map to the
        # Portuguese secondary 10/11/12 convention; other ranges as-is.
        year = curricular_year or 0
        if 1 <= year <= 3:
            return year + 9
        return year

    def _derived_code(self, turma, curricular_year):
        base_code = (getattr(turma, "code", "") or "").strip() if turma else ""
        if not base_code or not curricular_year:
            return ""
        return f"{self._display_year(curricular_year)}{base_code}"

    def _derived_label(self, turma, curricular_year):
        base_label = (getattr(turma, "label", "") or getattr(turma, "code", "") or "").strip() if turma else ""
        if not base_label or not curricular_year:
            return ""
        return f"{self._display_year(curricular_year)}.º {base_label}"

    def _build_preview(self, request, *, source_raw, target_raw):
        source_year = self._resolve_year(
            source_raw,
            field="source_school_year",
        )
        target_year = self._resolve_year(
            target_raw,
            field="target_school_year",
        )
        if source_year.id == target_year.id:
            raise ValidationError({"target_school_year": "O ano letivo de destino tem de ser diferente da origem."})

        source_placements = (
            ClassGroup.objects
            .filter(school_year=source_year, is_active=True)
            .select_related("school_year", "course", "turma")
            .order_by("course__name", "curricular_year", "code")
        )
        existing_target = {
            (cg.turma_id, cg.curricular_year): cg
            for cg in ClassGroup.objects
            .filter(school_year=target_year)
            .only("id", "turma_id", "curricular_year")
        }

        suggestions = []
        for placement in source_placements:
            final_year = self._final_curricular_year(placement.course)
            terminal = placement.curricular_year >= final_year
            target_curricular = placement.curricular_year + 1 if not terminal else None
            existing = (
                existing_target.get((placement.turma_id, target_curricular))
                if target_curricular is not None
                else None
            )
            student_count = placement.enrollments.filter(status=StudentEnrollment.STATUS_ENROLLED).count()
            suggestions.append({
                "source_placement_id": placement.id,
                "source_school_year_code": placement.school_year.code,
                "source_curricular_year": placement.curricular_year,
                "source_code": placement.code,
                "source_label": placement.label,
                "source_student_count": student_count,
                "course_id": placement.course_id,
                "course_name": placement.course.name,
                "course_code": placement.course.code,
                "turma_id": placement.turma_id,
                "turma_code": placement.turma.code if placement.turma else "",
                "turma_label": placement.turma.label if placement.turma else "",
                "terminal": terminal,
                "suggested_curricular_year": target_curricular,
                "suggested_code": (
                    self._derived_code(placement.turma, target_curricular)
                    if target_curricular is not None else ""
                ),
                "suggested_label": (
                    self._derived_label(placement.turma, target_curricular)
                    if target_curricular is not None else ""
                ),
                "existing_target_placement_id": existing.id if existing else None,
            })

        return Response({
            "source_school_year": {"id": source_year.id, "code": source_year.code},
            "target_school_year": {"id": target_year.id, "code": target_year.code, "status": target_year.status},
            "suggestions": suggestions,
            "suggestion_count": len(suggestions),
            "actionable_count": sum(1 for item in suggestions if not item["terminal"] and not item["existing_target_placement_id"]),
        })

    def get(self, request):
        return self._build_preview(
            request,
            source_raw=request.query_params.get("source_school_year") or request.query_params.get("source_school_year_id"),
            target_raw=request.query_params.get("target_school_year") or request.query_params.get("target_school_year_id"),
        )

    def _confirm(self, request, *, target_raw, source_raw=None):
        source_year = None
        if source_raw:
            source_year = self._resolve_year(source_raw, field="source_school_year")
        target_year = self._resolve_year(
            target_raw,
            field="target_school_year",
        )
        if source_year and source_year.id == target_year.id:
            raise ValidationError({"target_school_year": "O ano letivo de destino tem de ser diferente da origem."})
        items = request.data.get("placements") or []
        if not isinstance(items, list) or not items:
            raise ValidationError({"placements": "Forneça pelo menos uma colocação para criar."})

        created = []
        skipped = []
        errors = []
        for raw in items:
            if not isinstance(raw, dict):
                errors.append({"detail": "Item inválido."})
                continue
            turma_id = raw.get("turma_id")
            course_id = raw.get("course_id")
            curricular_year = raw.get("curricular_year")
            try:
                turma_id = int(turma_id)
                curricular_year = int(curricular_year)
            except (TypeError, ValueError):
                errors.append({"turma_id": turma_id, "detail": "turma_id e curricular_year são obrigatórios."})
                continue
            turma = Turma.objects.select_related("course").filter(pk=turma_id).first()
            if not turma:
                errors.append({"turma_id": turma_id, "detail": "Turma base inexistente."})
                continue
            if course_id is not None and int(course_id) != turma.course_id:
                errors.append({"turma_id": turma_id, "detail": "course_id não corresponde à turma base."})
                continue
            existing = ClassGroup.objects.filter(school_year=target_year, turma=turma).first()
            if existing:
                skipped.append({
                    "turma_id": turma.id,
                    "existing_placement_id": existing.id,
                    "reason": "Esta turma já existe neste ano letivo.",
                })
                continue
            try:
                placement = ClassGroup.objects.create(
                    school_year=target_year,
                    course=turma.course,
                    turma=turma,
                    curricular_year=curricular_year,
                    is_active=bool(raw.get("is_active", True)),
                )
            except (ValidationError, DjangoValidationError, IntegrityError) as exc:
                detail = getattr(exc, "message_dict", None) or getattr(exc, "messages", None) or str(exc)
                errors.append({"turma_id": turma.id, "detail": detail})
                continue
            created.append(ClassGroupSerializer(placement, context={"request": request}).data)

        return Response(
            {
                "target_school_year": {"id": target_year.id, "code": target_year.code},
                "created": created,
                "created_count": len(created),
                "skipped": skipped,
                "skipped_count": len(skipped),
                "errors": errors,
                "error_count": len(errors),
            },
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

    @transaction.atomic
    def post(self, request):
        return self._confirm(
            request,
            target_raw=request.data.get("target_school_year") or request.data.get("target_school_year_id"),
            source_raw=request.data.get("source_school_year") or request.data.get("source_school_year_id"),
        )


class AnnualClassGroupSchoolYearsView(APIView):
    permission_classes = [IsAuthenticated, IsSuperDirector]

    def get(self, request):
        active_director_filter = Q(
            class_groups__director_assignments__is_active=True,
            class_groups__director_assignments__status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
        )
        years = (
            SchoolYear.objects
            .annotate(
                active_class_group_count=Count(
                    "class_groups",
                    filter=Q(class_groups__is_active=True),
                    distinct=True,
                ),
                covered_course_count=Count(
                    "class_groups__course",
                    filter=Q(class_groups__is_active=True),
                    distinct=True,
                ),
                student_count=Count(
                    "class_groups__enrollments",
                    filter=Q(
                        class_groups__is_active=True,
                        class_groups__enrollments__status=StudentEnrollment.STATUS_ENROLLED,
                    ),
                    distinct=True,
                ),
                assigned_director_count=Count(
                    "class_groups__director_assignments__director",
                    filter=active_director_filter,
                    distinct=True,
                ),
            )
            .order_by("-starts_on", "-id")
        )
        rows = []
        for year in years:
            missing_director_count = (
                ClassGroup.objects
                .filter(school_year=year, is_active=True)
                .exclude(
                    director_assignments__is_active=True,
                    director_assignments__status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
                )
                .distinct()
                .count()
            )
            rows.append({
                "id": year.id,
                "code": year.code,
                "status": year.status,
                "starts_on": year.starts_on,
                "ends_on": year.ends_on,
                "active_class_group_count": year.active_class_group_count,
                "covered_course_count": year.covered_course_count,
                "student_count": year.student_count,
                "assigned_director_count": year.assigned_director_count,
                "missing_director_count": missing_director_count,
            })
        return Response({"results": rows, "count": len(rows)})


class AnnualClassGroupSchoolYearDetailView(APIView):
    permission_classes = [IsAuthenticated, IsSuperDirector]

    def get(self, request, school_year_id):
        school_year = get_object_or_404(SchoolYear, pk=school_year_id)
        qs = (
            ClassGroup.objects
            .filter(school_year=school_year)
            .select_related("school_year", "course", "turma")
            .order_by("course__name", "curricular_year", "code")
        )
        active = (request.query_params.get("active") or "").strip().lower()
        if active in {"1", "true", "yes"}:
            qs = qs.filter(is_active=True)
        elif active in {"0", "false", "no"}:
            qs = qs.filter(is_active=False)
        course_id = (request.query_params.get("course_id") or "").strip()
        if course_id:
            qs = qs.filter(course_id=course_id)
        curricular_year = (request.query_params.get("curricular_year") or "").strip()
        if curricular_year:
            qs = qs.filter(curricular_year=curricular_year)
        search = (request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(code__icontains=search)
                | Q(label__icontains=search)
                | Q(course__name__icontains=search)
                | Q(course__code__icontains=search)
                | Q(turma__code__icontains=search)
                | Q(turma__label__icontains=search)
            )
        return Response({
            "school_year": {
                "id": school_year.id,
                "code": school_year.code,
                "status": school_year.status,
                "starts_on": school_year.starts_on,
                "ends_on": school_year.ends_on,
            },
            "class_groups": ClassGroupSerializer(qs, many=True, context={"request": request}).data,
        })


class AnnualClassGroupPreparePreviewView(PlacementPreparationView):
    def post(self, request):
        return self._build_preview(
            request,
            source_raw=request.data.get("source_school_year") or request.data.get("source_school_year_id"),
            target_raw=request.data.get("target_school_year") or request.data.get("target_school_year_id"),
        )


class AnnualClassGroupPrepareConfirmView(PlacementPreparationView):
    @transaction.atomic
    def post(self, request):
        return self._confirm(
            request,
            target_raw=request.data.get("target_school_year") or request.data.get("target_school_year_id"),
            source_raw=request.data.get("source_school_year") or request.data.get("source_school_year_id"),
        )


class DirectorListView(ListAPIView):
    permission_classes = [IsAuthenticated, IsSuperDirector]
    serializer_class = DirectorSummarySerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["target_school_year"] = get_effective_school_year(self.request)
        return context

    def get_queryset(self):
        qs = DirectorProfile.objects.select_related("user", "onboarding_preferred_course").prefetch_related("director_courses__course")
        active = (self.request.query_params.get("active") or "").strip().lower()
        if active in {"1", "true", "yes"}:
            qs = qs.filter(is_active=True, user__is_active=True)
        elif active in {"0", "false", "no"}:
            qs = qs.filter(Q(is_active=False) | Q(user__is_active=False))
        return qs.order_by("user__email")


class SuperDirectorGroupListCreateView(APIView):
    permission_classes = [IsAuthenticated, IsSuperDirector]
    pagination_class = DefaultPagination

    def _queryset(self, request):
        # SuperDC is a platform-global responsibility: every operational group
        # is in scope regardless of supervisor memberships. The
        # ``IsSuperDirector`` permission already restricts the endpoint to
        # SuperDCs.
        del request  # scope is not narrowed by caller
        return (
            OperationalGroup.objects.all()
            .prefetch_related(
                "memberships__user",
                "group_courses__course",
                "group_courses__curricular_years",
                "group_courses__director_assignments__curricular_year",
                "group_courses__director_assignments__director",
            )
            .distinct()
            .order_by("name", "id")
        )

    def _serializer_context(self, request):
        try:
            return {"school_year": get_effective_school_year(request)}
        except Exception:
            return {}

    def _paginate(self, request, queryset):
        paginator = self.pagination_class()
        page = paginator.paginate_queryset(queryset, request, view=self)
        serializer = OperationalGroupSerializer(page, many=True, context=self._serializer_context(request))
        return paginator.get_paginated_response(serializer.data)

    def get(self, request):
        queryset = self._queryset(request)
        active = (request.query_params.get("active") or "").strip().lower()
        if active in {"1", "true", "yes"}:
            queryset = queryset.filter(is_active=True)
        elif active in {"0", "false", "no"}:
            queryset = queryset.filter(is_active=False)
        search = (request.query_params.get("search") or "").strip()
        if search:
            queryset = queryset.filter(
                Q(name__icontains=search)
                | Q(description__icontains=search)
            )
        return self._paginate(request, queryset)

    def post(self, request):
        serializer = OperationalGroupCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        director_ids = serializer.validated_data.get("director_ids", [])
        course_year_directors = (
            serializer.validated_data.get("course_year_directors")
            or serializer.validated_data.get("course_assignments")
            or []
        )
        course_scope_map = _build_course_scope_map(
            course_ids=serializer.validated_data.get("course_ids", []),
            shared_curricular_years=serializer.validated_data.get("curricular_years", []),
            course_scopes=serializer.validated_data.get("course_scopes", []),
        )
        if course_year_directors:
            course_scope_map = _build_course_scope_map_from_director_assignments(course_year_directors)
        course_ids = sorted(course_scope_map)
        is_active = serializer.validated_data.get("is_active", True)
        pending_group = OperationalGroup(is_active=is_active)
        _validate_active_group_course_uniqueness(
            group=pending_group,
            course_scope_map=course_scope_map,
            is_active=is_active,
        )

        with transaction.atomic():
            group = OperationalGroup.objects.create(
                name=serializer.validated_data["name"].strip(),
                description=(serializer.validated_data.get("description") or "").strip(),
                is_active=is_active,
            )
            OperationalGroupMembership.objects.create(
                group=group,
                user=request.user,
                role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
            )
            assigned_director_ids = {
                director_id
                for item in course_year_directors
                for director_id in item.get("director_ids", [])
            }
            for director_id in sorted(set(director_ids) | assigned_director_ids):
                OperationalGroupMembership.objects.get_or_create(
                    group=group,
                    user_id=director_id,
                    role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
                )
            _write_group_course_scopes(group, course_scope_map)
            if course_year_directors:
                _validate_group_scope_assignments(group, course_year_directors)
                _write_group_course_director_assignments(group, course_year_directors)
            else:
                _backfill_group_course_director_assignments_from_legacy_scope(group)

        group = (
            OperationalGroup.objects.filter(pk=group.pk)
            .prefetch_related(
                "memberships__user",
                "group_courses__course",
                "group_courses__curricular_years",
                "group_courses__director_assignments__curricular_year",
                "group_courses__director_assignments__director",
            )
            .get()
        )
        return Response(
            OperationalGroupSerializer(group, context=self._serializer_context(request)).data,
            status=status.HTTP_201_CREATED,
        )


class SuperDirectorGroupDirectorOptionsView(APIView):
    permission_classes = [IsAuthenticated, IsSuperDirector]

    def get(self, request):
        query = (request.query_params.get("q") or "").strip()
        course_id = (request.query_params.get("course_id") or "").strip()
        school_year = (request.query_params.get("school_year") or "").strip()
        qs = DirectorProfile.objects.select_related("user", "onboarding_preferred_course").filter(
            is_active=True,
            user__is_active=True,
        ).order_by("user__email")
        if course_id:
            director_filter = Q(director_courses__course_id=course_id, director_courses__is_active=True)
            if school_year:
                director_filter &= Q(director_courses__school_year__code=school_year)
            qs = qs.filter(director_filter)
        if query:
            qs = qs.filter(
                Q(user__email__icontains=query)
                | Q(user__first_name__icontains=query)
                | Q(user__last_name__icontains=query)
            )
        qs = qs.distinct()
        results = []
        for profile in qs[:200]:
            user = getattr(profile, "user", None)
            if not user:
                continue
            results.append(
                {
                    "id": user.id,
                    "email": user.email,
                    "full_name": (user.get_full_name() or "").strip() or user.email,
                    "onboarding_interest_submitted": bool(profile.onboarding_interest_submitted_at),
                    "preferred_course": (
                        {
                            "id": profile.onboarding_preferred_course_id,
                            "name": profile.onboarding_preferred_course.name,
                            "code": profile.onboarding_preferred_course.code,
                        }
                        if profile.onboarding_preferred_course_id
                        else None
                    ),
                    "preferred_area_text": profile.onboarding_preferred_area_text,
                    "onboarding_note": profile.onboarding_note,
                }
            )
        return Response(results)


class SuperDirectorGroupBaseView(APIView):
    permission_classes = [IsAuthenticated, IsSuperDirector]

    def get_group(self, request, group_id):
        # SuperDC has global access to every operational group; the
        # ``IsSuperDirector`` permission already gates the endpoint.
        del request  # scope is not narrowed by caller
        queryset = (
            OperationalGroup.objects.filter(pk=group_id)
            .prefetch_related(
                "memberships__user",
                "group_courses__course",
                "group_courses__curricular_years",
                "group_courses__director_assignments__curricular_year",
                "group_courses__director_assignments__director",
            )
            .distinct()
        )
        return get_object_or_404(queryset)

    def _serializer_context(self, request):
        try:
            return {"school_year": get_effective_school_year(request)}
        except Exception:
            return {}


def _course_link_curricular_year_values(link):
    years = getattr(link, "_prefetched_objects_cache", {}).get("curricular_years")
    if years is None and link.pk:
        years = link.curricular_years.all()
    return set(item.value for item in (years or []))


def _build_course_scope_map(*, course_ids=None, shared_curricular_years=None, course_scopes=None):
    if course_scopes:
        return {
            int(item["course_id"]): set(item.get("curricular_years") or [])
            for item in course_scopes
        }
    return {
        int(course_id): set(shared_curricular_years or [])
        for course_id in (course_ids or [])
    }


def _build_course_scope_map_from_director_assignments(course_year_directors):
    course_scope_map = {}
    for item in course_year_directors or []:
        course_scope_map.setdefault(int(item["course_id"]), set()).add(int(item["curricular_year"]))
    return course_scope_map


def _existing_group_course_scope_map(group):
    return {
        link.course_id: _course_link_curricular_year_values(link)
        for link in group.group_courses.all()
    }


def _single_group_course(group):
    links = list(group.group_courses.select_related("course").all())
    if len(links) != 1:
        raise ValidationError({"course_ids": "A área de coordenação deve ter exatamente um curso."})
    return links[0]


def _validate_group_scope_assignments(group, course_year_directors):
    group_course = _single_group_course(group)
    course_id = group_course.course_id
    errors = {}
    for index, item in enumerate(course_year_directors or []):
        item_course_id = int(item.get("course_id") or 0)
        class_group_id = item.get("class_group_id")
        director_ids = [int(value) for value in item.get("director_ids") or []]
        if item_course_id != course_id:
            errors[str(index)] = "O âmbito só pode usar o curso próprio desta área de coordenação."
            continue
        class_group = ClassGroup.objects.filter(pk=class_group_id, is_active=True).first()
        if not class_group or class_group.course_id != course_id:
            errors[str(index)] = "Selecione uma turma válida dentro do curso desta área."
            continue
        class_school_year = class_group.school_year
        for director_id in director_ids:
            director_profile = DirectorProfile.objects.filter(
                user_id=director_id,
                is_active=True,
                user__is_active=True,
            ).first()
            if not director_profile:
                errors[str(index)] = "O Diretor selecionado está inativo ou não existe."
                break
            if not DirectorCourse.objects.filter(
                director=director_profile,
                course_id=course_id,
                school_year=class_school_year,
                is_active=True,
            ).exists():
                errors[str(index)] = "O Diretor selecionado não está associado a este curso neste ano letivo."
                break
            conflict = OperationalGroupCourseDirectorAssignment.objects.filter(
                director_id=director_id,
                group_course__course_id=course_id,
                class_group__school_year=class_school_year,
                is_active=True,
                status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
            ).exclude(group_course__group=group, class_group_id=class_group.id).exists()
            if conflict:
                errors[str(index)] = "O Diretor já tem uma turma ativa neste curso e ano letivo."
                break
    if errors:
        raise ValidationError({"course_year_directors": errors})


OPERATIONAL_DIRECTOR_CHANGE_REASONS = {
    "sick_leave",
    "leave",
    "extended_absence",
    "left_school",
    "internal_change",
    "service_redistribution",
    "other",
}


def _single_active_assignment_for_class_group(*, group_course, class_group):
    return (
        OperationalGroupCourseDirectorAssignment.objects.filter(
            group_course=group_course,
            class_group=class_group,
            is_active=True,
            status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
        )
        .select_related("director", "curricular_year", "class_group", "group_course")
        .first()
    )


def _validate_director_can_take_class_group(*, director_id, course_id, school_year):
    director_profile = DirectorProfile.objects.filter(
        user_id=director_id,
        is_active=True,
        user__is_active=True,
    ).first()
    if not director_profile:
        raise ValidationError({"new_director_id": "O Diretor selecionado está inativo ou não existe."})
    if not DirectorCourse.objects.filter(
        director=director_profile,
        course_id=course_id,
        school_year=school_year,
        is_active=True,
    ).exists():
        raise ValidationError({"new_director_id": "O Diretor selecionado não está associado a este curso neste ano letivo."})
    return director_profile


def _create_or_reactivate_operational_assignment(
    *,
    group_course,
    curricular_year,
    class_group,
    director_id,
    changed_by,
    reason,
    note,
    effective_from,
):
    now = timezone.now()
    effective_at = timezone.make_aware(datetime.combine(effective_from, time.min), timezone.get_current_timezone())
    previous = (
        OperationalGroupCourseDirectorAssignment.objects.filter(
            group_course=group_course,
            curricular_year=curricular_year,
            class_group=class_group,
            director_id=director_id,
        )
        .order_by("-updated_at", "-id")
        .first()
    )
    if previous:
        previous.is_active = True
        previous.status = OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE
        previous.requires_director_replacement = False
        previous.assigned_at = effective_at
        previous.ended_at = None
        previous.effective_from = effective_from
        previous.changed_at = now
        previous.changed_by = changed_by
        previous.replacement_reason = reason
        previous.replacement_note = note
        previous.replaced_by = None
        previous.save(
            update_fields=[
                "is_active",
                "status",
                "requires_director_replacement",
                "assigned_at",
                "ended_at",
                "effective_from",
                "changed_at",
                "changed_by",
                "replacement_reason",
                "replacement_note",
                "replaced_by",
                "updated_at",
            ]
        )
        return previous
    return OperationalGroupCourseDirectorAssignment.objects.create(
        group_course=group_course,
        curricular_year=curricular_year,
        class_group=class_group,
        director_id=director_id,
        status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
        is_active=True,
        requires_director_replacement=False,
        assigned_at=effective_at,
        effective_from=effective_from,
        changed_at=now,
        changed_by=changed_by,
        replacement_reason=reason,
        replacement_note=note,
    )


def _write_group_course_scopes(group, course_scope_map):
    for course_id, curricular_year_values in course_scope_map.items():
        link, _ = OperationalGroupCourse.objects.get_or_create(group=group, course_id=course_id)
        if curricular_year_values:
            supported_values = set(curricular_year_values) & SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES
            link.curricular_years.set(CurricularYear.objects.filter(value__in=supported_values, is_active=True))
        else:
            link.curricular_years.clear()


def _active_curricular_year_values():
    return set(
        CurricularYear.objects.filter(
            is_active=True,
            value__in=SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES,
        ).values_list("value", flat=True)
    )


def _write_group_course_director_assignments(group, course_year_directors):
    active_years_by_value = {
        item.value: item
        for item in CurricularYear.objects.filter(
            is_active=True,
            value__in=SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES,
        )
    }
    course_ids = {int(item["course_id"]) for item in course_year_directors or []}
    desired = {}
    submitted_assignment_keys = set()
    for item in course_year_directors or []:
        course_id = int(item["course_id"])
        curricular_year_value = int(item["curricular_year"])
        curricular_year = active_years_by_value.get(curricular_year_value)
        if not curricular_year:
            continue
        link, _ = OperationalGroupCourse.objects.get_or_create(group=group, course_id=course_id)
        class_group = None
        if item.get("class_group_id"):
            class_group = ClassGroup.objects.filter(
                id=item.get("class_group_id"),
                course_id=course_id,
                curricular_year=curricular_year_value,
                is_active=True,
            ).first()
            if not class_group:
                continue
        elif item.get("class_group_code"):
            continue
        else:
            continue
        director_ids = [int(value) for value in item.get("director_ids") or []]
        submitted_assignment_keys.add((link.id, curricular_year.id, getattr(class_group, "id", None)))
        if director_ids:
            desired[(link.id, curricular_year.id, getattr(class_group, "id", None))] = {
                "group_course": link,
                "curricular_year": curricular_year,
                "class_group": class_group,
                "director_id": director_ids[0],
            }

    now = timezone.now()
    active_assignments = list(
        OperationalGroupCourseDirectorAssignment.objects.filter(
            group_course__group=group,
            is_active=True,
            status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
        )
    )
    active_by_key = {
        (assignment.group_course_id, assignment.curricular_year_id, assignment.class_group_id): assignment
        for assignment in active_assignments
    }
    for assignment in active_assignments:
        key = (assignment.group_course_id, assignment.curricular_year_id, assignment.class_group_id)
        if key not in submitted_assignment_keys:
            continue
        target = desired.get(key)
        if not target or target["director_id"] != assignment.director_id:
            assignment.is_active = False
            assignment.status = OperationalGroupCourseDirectorAssignment.STATUS_REPLACED if target else OperationalGroupCourseDirectorAssignment.STATUS_ENDED
            assignment.ended_at = now
            assignment.replacement_reason = assignment.replacement_reason or "scope_update"
            assignment.save(update_fields=["is_active", "status", "ended_at", "replacement_reason", "updated_at"])

    rows = []
    for key, target in desired.items():
        current = active_by_key.get(key)
        if current and current.director_id == target["director_id"]:
            continue
        previous = (
            OperationalGroupCourseDirectorAssignment.objects.filter(
                group_course=target["group_course"],
                curricular_year=target["curricular_year"],
                class_group=target["class_group"],
                director_id=target["director_id"],
                is_active=False,
            )
            .order_by("-updated_at", "-id")
            .first()
        )
        if previous:
            previous.is_active = True
            previous.status = OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE
            previous.assigned_at = now
            previous.ended_at = None
            previous.replacement_reason = ""
            previous.replacement_note = ""
            previous.replaced_by = None
            previous.save(
                update_fields=[
                    "is_active",
                    "status",
                    "assigned_at",
                    "ended_at",
                    "replacement_reason",
                    "replacement_note",
                    "replaced_by",
                    "updated_at",
                ]
            )
            continue
        rows.append(
            OperationalGroupCourseDirectorAssignment(
                group_course=target["group_course"],
                curricular_year=target["curricular_year"],
                class_group=target["class_group"],
                director_id=target["director_id"],
                status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
                is_active=True,
            )
        )
    if rows:
        OperationalGroupCourseDirectorAssignment.objects.bulk_create(rows, ignore_conflicts=True)
    for course_id in course_ids:
        link = OperationalGroupCourse.objects.get(group=group, course_id=course_id)
        year_values = [
            int(item["curricular_year"])
            for item in course_year_directors or []
            if int(item["course_id"]) == course_id
        ]
        link.curricular_years.set(
            CurricularYear.objects.filter(
                value__in=set(year_values) & SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES,
                is_active=True,
            )
        )


def _backfill_group_course_director_assignments_from_legacy_scope(group):
    director_ids = list(
        OperationalGroupMembership.objects.filter(
            group=group,
            role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
        ).values_list("user_id", flat=True)
    )
    if not director_ids:
        OperationalGroupCourseDirectorAssignment.objects.filter(group_course__group=group).delete()
        return
    active_years = list(
        CurricularYear.objects.filter(
            is_active=True,
            value__in=SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES,
        ).order_by("ordering", "value")
    )
    try:
        from users.utils.school_years import get_active_school_year
        target_school_year = get_active_school_year()
    except Exception:
        target_school_year = None
    rows = []
    OperationalGroupCourseDirectorAssignment.objects.filter(group_course__group=group).delete()
    for link in OperationalGroupCourse.objects.filter(group=group).prefetch_related("curricular_years"):
        years = list(link.curricular_years.all()) or active_years
        for year in years:
            class_group_qs = ClassGroup.objects.filter(
                course=link.course,
                curricular_year=year.value,
                is_active=True,
            )
            if target_school_year is not None:
                class_group_qs = class_group_qs.filter(school_year=target_school_year)
            class_groups = list(class_group_qs)
            if not class_groups:
                # The "no_active_assignment_without_class_group" check constraint
                # forbids active OGCDA rows with a null ``class_group``. When no
                # ClassGroup exists yet for this combination we cannot backfill
                # the assignment automatically — the Super Director must create
                # the turma first and then provision the DC through the explicit
                # assignment flow.
                continue
            rows.extend(
                OperationalGroupCourseDirectorAssignment(
                    group_course=link,
                    curricular_year=year,
                    class_group=class_group,
                    director_id=director_id,
                    status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
                    is_active=True,
                )
                for class_group in class_groups
                for director_id in director_ids
            )
    if rows:
        OperationalGroupCourseDirectorAssignment.objects.bulk_create(rows, ignore_conflicts=True)


def _curricular_year_scopes_overlap(first_values, second_values):
    first = set(first_values or [])
    second = set(second_values or [])
    if not first or not second:
        return True
    return bool(first & second)


def _validate_active_group_course_uniqueness(*, group, course_scope_map, is_active=None):
    target_active = group.is_active if is_active is None else bool(is_active)
    if not target_active or not course_scope_map:
        return

    conflicts = (
        OperationalGroupCourse.objects.filter(
            course_id__in=course_scope_map.keys(),
            group__is_active=True,
        )
        .exclude(group_id=group.id)
        .select_related("group", "course")
        .prefetch_related("curricular_years")
        .order_by("course__name", "group__name")
    )
    if not conflicts.exists():
        return

    conflict_messages = []
    seen_course_ids = set()
    for item in conflicts:
        course = getattr(item, "course", None)
        linked_group = getattr(item, "group", None)
        if not course or not linked_group or item.course_id in seen_course_ids:
            continue
        seen_course_ids.add(item.course_id)
        course_label = course.code and f"{course.name} ({course.code})" or course.name
        conflict_messages.append(f"{course_label}: {linked_group.name}")

    if not conflict_messages:
        return

    raise ValidationError(
        {
            "course_ids": [
                "Um curso só pode pertencer a uma área de coordenação ativa."
            ],
            "conflicts": conflict_messages,
        }
    )


def _replace_group_courses(group, course_ids):
    desired_ids = set(int(course_id) for course_id in course_ids or [])
    current_links = {
        link.course_id: link
        for link in OperationalGroupCourse.objects.filter(group=group).prefetch_related("director_assignments")
    }
    removed_links = [link for course_id, link in current_links.items() if course_id not in desired_ids]
    blocked = []
    for link in removed_links:
        if link.director_assignments.exists():
            course = getattr(link, "course", None)
            blocked.append(course.code or course.name if course else str(link.course_id))
    if blocked:
        raise ValidationError(
            {
                "course_ids": (
                    "Não é possível remover curso(s) com responsabilidades ou histórico operacional associado: "
                    f"{', '.join(blocked)}."
                )
            }
        )

    for course_id in sorted(desired_ids):
        OperationalGroupCourse.objects.get_or_create(group=group, course_id=course_id)
    for link in removed_links:
        link.delete()


class SuperDirectorGroupDetailView(SuperDirectorGroupBaseView):
    def get(self, request, group_id):
        group = self.get_group(request, group_id)
        return Response(
            OperationalGroupSerializer(group, context=self._serializer_context(request)).data
        )

    def patch(self, request, group_id):
        group = self.get_group(request, group_id)
        serializer = OperationalGroupUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        next_is_active = serializer.validated_data.get("is_active", group.is_active)
        next_course_ids = serializer.validated_data.get("course_ids")
        course_scope_map = (
            {int(course_id): set() for course_id in next_course_ids}
            if next_course_ids is not None
            else _existing_group_course_scope_map(group)
        )
        _validate_active_group_course_uniqueness(
            group=group,
            course_scope_map=course_scope_map,
            is_active=next_is_active,
        )
        with transaction.atomic():
            if next_course_ids is not None:
                _replace_group_courses(group, next_course_ids)
            update_fields = []
            for field, value in serializer.validated_data.items():
                if field == "course_ids":
                    continue
                setattr(group, field, value.strip() if isinstance(value, str) else value)
                update_fields.append(field)
            if update_fields:
                group.save(update_fields=update_fields + ["updated_at"])
        refreshed = self.get_group(request, group_id)
        return Response(
            OperationalGroupSerializer(refreshed, context=self._serializer_context(request)).data
        )


class SuperDirectorGroupMembersView(SuperDirectorGroupBaseView):
    def post(self, request, group_id):
        group = self.get_group(request, group_id)
        serializer = OperationalGroupMembersSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        director_ids = serializer.validated_data["director_ids"]

        with transaction.atomic():
            OperationalGroupMembership.objects.filter(
                group=group,
                role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
            ).exclude(user_id__in=director_ids).delete()
            OperationalGroupCourseDirectorAssignment.objects.filter(
                group_course__group=group,
            ).exclude(director_id__in=director_ids).delete()
            for director_id in director_ids:
                OperationalGroupMembership.objects.get_or_create(
                    group=group,
                    user_id=director_id,
                    role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
                )

        refreshed = self.get_group(request, group_id)
        return Response(
            OperationalGroupSerializer(refreshed, context=self._serializer_context(request)).data
        )


class SuperDirectorGroupCoursesView(SuperDirectorGroupBaseView):
    def post(self, request, group_id):
        group = self.get_group(request, group_id)
        serializer = OperationalGroupCoursesSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        course_year_directors = (
            serializer.validated_data.get("course_year_directors")
            or serializer.validated_data.get("course_assignments")
            or []
        )
        course_scope_map = _build_course_scope_map(
            course_ids=serializer.validated_data.get("course_ids", []),
            shared_curricular_years=serializer.validated_data.get("curricular_years", []),
            course_scopes=serializer.validated_data.get("course_scopes", []),
        )
        if course_year_directors:
            course_scope_map = _build_course_scope_map_from_director_assignments(course_year_directors)
        group_course = _single_group_course(group)
        if set(course_scope_map.keys()) != {group_course.course_id}:
            return Response(
                {"course_ids": "O âmbito só pode ser atualizado para o curso próprio desta área de coordenação."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        _validate_active_group_course_uniqueness(group=group, course_scope_map=course_scope_map)
        if course_year_directors:
            try:
                _validate_group_scope_assignments(group, course_year_directors)
            except ValidationError as exc:
                return Response(exc.detail, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            _write_group_course_scopes(group, course_scope_map)
            if course_year_directors:
                assigned_director_ids = {
                    director_id
                    for item in course_year_directors
                    for director_id in item.get("director_ids", [])
                }
                for director_id in sorted(assigned_director_ids):
                    OperationalGroupMembership.objects.get_or_create(
                        group=group,
                        user_id=director_id,
                        role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
                    )
                _write_group_course_director_assignments(group, course_year_directors)
            else:
                _backfill_group_course_director_assignments_from_legacy_scope(group)

        refreshed = self.get_group(request, group_id)
        return Response(
            OperationalGroupSerializer(refreshed, context=self._serializer_context(request)).data
        )


class SuperDirectorGroupDirectorAssignmentActionView(SuperDirectorGroupBaseView):
    def post(self, request, group_id):
        group = self.get_group(request, group_id)
        group_course = _single_group_course(group)
        action = (request.data.get("action") or "").strip().lower()
        class_group_id = request.data.get("class_group_id")
        current_director_id = request.data.get("current_director_id")
        new_director_id = request.data.get("new_director_id")
        reason = (request.data.get("reason") or "").strip()
        note = (request.data.get("note") or "").strip()
        effective_from_raw = (request.data.get("effective_from") or "").strip()

        if not action:
            if current_director_id and new_director_id:
                action = "replace"
            elif current_director_id and request.data.get("temporary_supervision"):
                action = "clear"
            elif new_director_id:
                action = "reactivate"
        if action == "suspend":
            action = "clear"

        if action not in {"assign", "replace", "clear", "reactivate"}:
            return Response({"action": "Ação operacional inválida."}, status=status.HTTP_400_BAD_REQUEST)
        if action in {"replace", "clear"} and (not reason or reason not in OPERATIONAL_DIRECTOR_CHANGE_REASONS):
            return Response({"reason": "Selecione um motivo válido."}, status=status.HTTP_400_BAD_REQUEST)
        effective_from = parse_date(effective_from_raw)
        if not effective_from:
            return Response({"effective_from": "Indique uma data efetiva válida."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            class_group_id = int(class_group_id)
        except (TypeError, ValueError):
            return Response({"class_group_id": "Selecione uma turma válida."}, status=status.HTTP_400_BAD_REQUEST)

        class_group = ClassGroup.objects.filter(pk=class_group_id, is_active=True).select_related("course", "school_year").first()
        if (
            not class_group
            or class_group.course_id != group_course.course_id
        ):
            return Response(
                {"class_group_id": "Selecione uma turma válida dentro do curso desta área."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        curricular_year = CurricularYear.objects.filter(value=class_group.curricular_year, is_active=True).first()
        if not curricular_year:
            return Response({"class_group_id": "A turma não tem ano de escolaridade válido."}, status=status.HTTP_400_BAD_REQUEST)

        active_assignment = _single_active_assignment_for_class_group(group_course=group_course, class_group=class_group)

        try:
            current_director_id = int(current_director_id) if current_director_id else None
            new_director_id = int(new_director_id) if new_director_id else None
        except (TypeError, ValueError):
            return Response({"director_id": "Diretor inválido."}, status=status.HTTP_400_BAD_REQUEST)

        history_exists = OperationalGroupCourseDirectorAssignment.objects.filter(
            group_course=group_course,
            class_group=class_group,
        ).exists()

        if action in {"replace", "clear"}:
            if not active_assignment:
                return Response({"current_director_id": "Esta turma não tem Diretor ativo."}, status=status.HTTP_400_BAD_REQUEST)
            if current_director_id and active_assignment.director_id != current_director_id:
                return Response({"current_director_id": "O Diretor atual já não corresponde ao âmbito ativo."}, status=status.HTTP_400_BAD_REQUEST)
        if action == "assign":
            if active_assignment:
                return Response({"class_group_id": "Esta turma já tem Diretor ativo."}, status=status.HTTP_400_BAD_REQUEST)
            if history_exists:
                return Response({"action": "Use Reativar Diretor para uma turma com histórico."}, status=status.HTTP_400_BAD_REQUEST)
        if action == "reactivate" and active_assignment and active_assignment.director_id == new_director_id:
            return Response({"class_group_id": "Este Diretor já está ativo nesta turma."}, status=status.HTTP_400_BAD_REQUEST)

        if action == "replace" and not new_director_id:
            return Response({"new_director_id": "Selecione o Diretor substituto."}, status=status.HTTP_400_BAD_REQUEST)
        if action == "clear" and new_director_id:
            return Response({"new_director_id": "Colocar sem DC não deve indicar substituto."}, status=status.HTTP_400_BAD_REQUEST)
        if action in {"assign", "reactivate"} and not new_director_id:
            return Response({"new_director_id": "Selecione o Diretor a atribuir."}, status=status.HTTP_400_BAD_REQUEST)

        if new_director_id:
            try:
                _validate_director_can_take_class_group(
                    director_id=new_director_id,
                    course_id=group_course.course_id,
                    school_year=class_group.school_year,
                )
            except ValidationError as exc:
                return Response(exc.detail, status=status.HTTP_400_BAD_REQUEST)
            conflict = (
                OperationalGroupCourseDirectorAssignment.objects.filter(
                    director_id=new_director_id,
                    group_course__course_id=group_course.course_id,
                    class_group__school_year=class_group.school_year,
                    is_active=True,
                    status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
                )
                .exclude(group_course=group_course, class_group=class_group)
                .exists()
            )
            if conflict:
                return Response(
                    {"new_director_id": "O Diretor já tem uma turma ativa neste curso e ano letivo."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        now = timezone.now()
        effective_at = timezone.make_aware(datetime.combine(effective_from, time.min), timezone.get_current_timezone())
        with transaction.atomic():
            if action == "replace":
                active_assignment.is_active = False
                active_assignment.status = OperationalGroupCourseDirectorAssignment.STATUS_REPLACED
                active_assignment.requires_director_replacement = False
                active_assignment.ended_at = effective_at
                active_assignment.effective_from = effective_from
                active_assignment.changed_at = now
                active_assignment.changed_by = request.user
                active_assignment.replacement_reason = reason
                active_assignment.replacement_note = note
                active_assignment.save(
                    update_fields=[
                        "is_active",
                        "status",
                        "requires_director_replacement",
                        "ended_at",
                        "effective_from",
                        "changed_at",
                        "changed_by",
                        "replacement_reason",
                        "replacement_note",
                        "updated_at",
                    ]
                )
                new_assignment = _create_or_reactivate_operational_assignment(
                    group_course=group_course,
                    curricular_year=curricular_year,
                    class_group=class_group,
                    director_id=new_director_id,
                    changed_by=request.user,
                    reason=reason,
                    note=note,
                    effective_from=effective_from,
                )
                active_assignment.replaced_by = new_assignment
                active_assignment.save(update_fields=["replaced_by", "updated_at"])
            elif action == "clear":
                active_assignment.is_active = False
                active_assignment.status = OperationalGroupCourseDirectorAssignment.STATUS_ENDED
                active_assignment.requires_director_replacement = True
                active_assignment.ended_at = effective_at
                active_assignment.effective_from = effective_from
                active_assignment.changed_at = now
                active_assignment.changed_by = request.user
                active_assignment.end_reason = reason
                active_assignment.end_note = note
                active_assignment.save(
                    update_fields=[
                        "is_active",
                        "status",
                        "requires_director_replacement",
                        "ended_at",
                        "effective_from",
                        "changed_at",
                        "changed_by",
                        "end_reason",
                        "end_note",
                        "updated_at",
                    ]
                )
            else:
                if active_assignment and active_assignment.director_id != new_director_id:
                    active_assignment.is_active = False
                    active_assignment.status = OperationalGroupCourseDirectorAssignment.STATUS_REPLACED
                    active_assignment.requires_director_replacement = False
                    active_assignment.ended_at = effective_at
                    active_assignment.effective_from = effective_from
                    active_assignment.changed_at = now
                    active_assignment.changed_by = request.user
                    active_assignment.replacement_reason = reason
                    active_assignment.replacement_note = note
                    active_assignment.save(
                        update_fields=[
                            "is_active",
                            "status",
                            "requires_director_replacement",
                            "ended_at",
                            "effective_from",
                            "changed_at",
                            "changed_by",
                            "replacement_reason",
                            "replacement_note",
                            "updated_at",
                        ]
                    )
                _create_or_reactivate_operational_assignment(
                    group_course=group_course,
                    curricular_year=curricular_year,
                    class_group=class_group,
                    director_id=new_director_id,
                    changed_by=request.user,
                    reason=reason,
                    note=note,
                    effective_from=effective_from,
                )

            OperationalGroupMembership.objects.get_or_create(
                group=group,
                user_id=new_director_id,
                role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
            ) if new_director_id else None

        refreshed = self.get_group(request, group_id)
        return Response(
            OperationalGroupSerializer(refreshed, context=self._serializer_context(request)).data
        )


class SuperDirectorClassGroupDirectorHistoryView(APIView):
    permission_classes = [IsAuthenticated, IsSuperDirector]

    def get(self, request, class_group_id):
        class_group = get_object_or_404(ClassGroup.objects.select_related("school_year", "course"), pk=class_group_id)
        # SuperDC is platform-global: ``IsSuperDirector`` already restricts
        # the endpoint, and there are no per-class supervisor checks.
        del request  # scope is not narrowed by supervisor memberships
        rows = []
        assignments = (
            OperationalGroupCourseDirectorAssignment.objects.filter(class_group=class_group)
            .select_related("director", "changed_by", "replaced_by", "replaced_by__director")
            .order_by("-assigned_at", "-id")
        )
        for assignment in assignments:
            director = assignment.director
            rows.append(
                {
                    "id": assignment.id,
                    "status": assignment.status,
                    "director": {
                        "id": director.id,
                        "email": director.email,
                        "full_name": (director.get_full_name() or "").strip() or director.email,
                    },
                    "assigned_at": assignment.assigned_at.isoformat() if assignment.assigned_at else None,
                    "ended_at": assignment.ended_at.isoformat() if assignment.ended_at else None,
                    "effective_from": assignment.effective_from.isoformat() if assignment.effective_from else None,
                    "replacement_reason": assignment.replacement_reason,
                    "replacement_note": assignment.replacement_note,
                    "end_reason": assignment.end_reason,
                    "end_note": assignment.end_note,
                    "changed_at": assignment.changed_at.isoformat() if assignment.changed_at else None,
                    "changed_by": (
                        {
                            "id": assignment.changed_by_id,
                            "email": assignment.changed_by.email,
                            "full_name": (assignment.changed_by.get_full_name() or "").strip() or assignment.changed_by.email,
                        }
                        if assignment.changed_by_id
                        else None
                    ),
                    "replaced_by": (
                        {
                            "id": assignment.replaced_by_id,
                            "director_id": assignment.replaced_by.director_id,
                            "director_email": assignment.replaced_by.director.email,
                        }
                        if assignment.replaced_by_id
                        else None
                    ),
                }
            )
        return Response({"class_group_id": class_group.id, "results": rows})


class SuperDirectorDashboardQueuesView(APIView):
    permission_classes = [IsAuthenticated, IsSuperDirector]

    def get(self, request):
        year = get_effective_school_year(request)
        now = timezone.now()
        preview_size_raw = (request.query_params.get("preview_size") or "6").strip()
        try:
            preview_size = int(preview_size_raw)
        except (TypeError, ValueError):
            preview_size = 6
        preview_size = max(1, min(preview_size, 20))

        from internships.models import InternshipAssignment

        enrollments_qs = (
            StudentEnrollment.objects.select_related(
                "student_profile",
                "student_profile__user",
                "student_profile__details",
                "course",
                "school_year",
            )
            .filter(
                school_year=year,
                status=StudentEnrollment.STATUS_ENROLLED,
            )
            .order_by("student_profile__user__email")
        )
        if not request.user.is_staff:
            course_ids = policy.director_course_ids(
                request.user,
                school_year=year.code,
                request=request,
            )
            # ``None`` means unrestricted (super_director platform-global scope);
            # an empty set means the actor has no course access for this context.
            if course_ids is not None:
                if not course_ids:
                    return Response(
                        {
                            "unassigned_students": {"count": 0, "results": []},
                            "pending_company_invites": {"count": 0, "results": []},
                        }
                    )
                enrollments_qs = enrollments_qs.filter(course_id__in=course_ids)
        open_assignment_exists = InternshipAssignment.objects.filter(
            enrollment_id=OuterRef("pk"),
            status__in=_blocking_assignment_statuses(),
        )
        unassigned_qs = enrollments_qs.annotate(has_open_assignment=Exists(open_assignment_exists)).filter(
            has_open_assignment=False
        )
        unassigned_preview = []
        for enrollment in unassigned_qs[:preview_size]:
            student_user = enrollment.student_profile.user
            details = getattr(enrollment.student_profile, "details", None)
            full_name = ""
            if details and getattr(details, "full_name", ""):
                full_name = details.full_name
            if not full_name:
                full_name = (student_user.get_full_name() or "").strip()
            student_number = getattr(details, "student_number", "") or getattr(enrollment.student_profile, "student_number", "")
            full_name = normalize_student_display_name(full_name, email=student_user.email, process_number=student_number)
            student_label = full_name or student_user.email or "Aluno"
            unassigned_preview.append(
                {
                    "enrollment_id": enrollment.id,
                    "student_id": student_user.id,
                    "student_email": student_user.email,
                    "student_label": student_label,
                    "course_id": enrollment.course_id,
                    "course_name": enrollment.course.name if enrollment.course else "",
                    "school_year": enrollment.school_year.code,
                    "status": enrollment.status,
                }
            )

        pending_company_invites_qs = (
            Invitation.objects.select_related("created_by")
            .filter(
                Q(role="company") | Q(target_role="company"),
                accepted=False,
                revoked_at__isnull=True,
            )
            .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
            .order_by("-created_at")
        )
        if not request.user.is_staff and course_ids is not None:
            pending_company_invites_qs = pending_company_invites_qs.filter(
                Q(created_by=request.user) | Q(invitation_courses__course_id__in=course_ids)
            ).distinct()
        pending_company_invites_preview = [
            {
                "id": invite.id,
                "email": invite.email,
                "target_role": invite.target_role or invite.role,
                "created_at": invite.created_at,
                "expires_at": invite.expires_at,
                "created_by_email": invite.created_by.email if invite.created_by else "",
            }
            for invite in pending_company_invites_qs[:preview_size]
        ]

        return Response(
            {
                "unassigned_students": {
                    "count": unassigned_qs.count(),
                    "results": unassigned_preview,
                },
                "pending_company_invites": {
                    "count": pending_company_invites_qs.count(),
                    "results": pending_company_invites_preview,
                },
            }
        )


class OperationalDashboardView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        acting_context = get_request_acting_context(request, user)
        if not user or not user.is_authenticated or acting_context not in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}:
            raise PermissionDenied("Sem permissões para o dashboard operacional.")

        year = get_effective_school_year(request)
        scope_entries = get_course_scope_entries_for_context(user, acting_context, school_year=year.code)
        # ``None`` means unrestricted (super_director platform-global scope):
        # treat as "every course" so the downstream ``course_id__in`` filters
        # produce a complete dashboard instead of an empty payload.
        if scope_entries is None:
            course_ids = sorted(Course.objects.values_list("id", flat=True))
        else:
            course_ids = sorted({entry["course_id"] for entry in scope_entries})
        courses = list(Course.objects.filter(id__in=course_ids).order_by("name").values("id", "code", "name"))
        onboarding_interest = None
        if acting_context == DIRECTOR_CONTEXT:
            profile = getattr(user, "director_profile", None)
            if profile:
                preferred_course = getattr(profile, "onboarding_preferred_course", None)
                onboarding_interest = {
                    "submitted": bool(profile.onboarding_interest_submitted_at),
                    "preferred_course": (
                        {
                            "id": preferred_course.id,
                            "name": preferred_course.name,
                            "code": preferred_course.code,
                        }
                        if preferred_course
                        else None
                    ),
                    "preferred_area_text": profile.onboarding_preferred_area_text,
                    "note": profile.onboarding_note,
                    "submitted_at": profile.onboarding_interest_submitted_at,
                }

        empty_payload = {
            "requires_scope": not bool(course_ids),
            "message": (
                "Ainda não existe um âmbito operacional atribuído ao seu perfil. "
                "Aguarde a atribuição pelo Super Diretor."
                if not course_ids
                else ""
            ),
            "scope": {
                "school_year": year.code,
                "course_count": len(courses),
                "courses": courses,
                "has_operational_scope": bool(course_ids),
                "onboarding_interest": onboarding_interest,
            },
            "students": {
                "total": 0,
                "without_assignment": 0,
                "with_active_assignment": 0,
                "with_completed_assignment": 0,
            },
            "applications": {
                "total": 0,
                "applied": 0,
                "shortlisted": 0,
                "rejected": 0,
                "withdrawn": 0,
            },
            "assignments": {
                "proposed": 0,
                "accepted": 0,
                "declined": 0,
                "cancelled": 0,
                "completed": 0,
            },
            "internships": {
                "total": 0,
                "with_candidates": 0,
                "with_assignments": 0,
                "active_companies_with_interns": 0,
            },
            "timesheets": {
                "assignments_with_pending_progress": 0,
                "assignments_near_completion": 0,
                "completed_with_company_evaluation": 0,
            },
            "attention": {
                "students_without_assignment_count": 0,
                "assignments_with_pending_progress_count": 0,
                "assignments_near_completion_count": 0,
                "students_without_assignment_preview": [],
                "assignments_with_pending_progress_preview": [],
                "assignments_near_completion_preview": [],
            },
            "by_course": [],
        }
        if not course_ids:
            return Response(empty_payload)

        from internships.models import CandidateApplication, Internship, InternshipAssignment, TimesheetEntry

        preview_limit = 5
        enrollments_qs = (
            StudentEnrollment.objects.select_related(
                "student_profile",
                "student_profile__user",
                "student_profile__details",
                "course",
            )
            .filter(
                school_year=year,
                status=StudentEnrollment.STATUS_ENROLLED,
            )
        )
        enrollments_qs = filter_queryset_by_course_scope_entries(enrollments_qs, scope_entries)
        applications_qs = CandidateApplication.objects.filter(
            school_year=year,
            internship_offer__course_id__in=course_ids,
        )
        scoped_application_enrollment = StudentEnrollment.objects.filter(
            student_profile__user_id=OuterRef("student_id"),
            school_year=year,
            course_id=OuterRef("internship_offer__course_id"),
        )
        scoped_application_enrollment = filter_queryset_by_course_scope_entries(
            scoped_application_enrollment,
            scope_entries,
        )
        applications_qs = applications_qs.filter(Exists(scoped_application_enrollment))
        assignments_qs = InternshipAssignment.objects.select_related(
            "internship",
            "internship__company",
            "internship__course",
            "enrollment",
            "enrollment__school_year",
            "enrollment__student_profile",
            "enrollment__student_profile__user",
            "enrollment__student_profile__details",
        ).filter(
            enrollment__school_year=year,
        )
        assignments_qs = filter_queryset_by_course_scope_entries(
            assignments_qs,
            scope_entries,
            course_field="enrollment__course_id",
            curricular_year_field="enrollment__curricular_year",
            class_group_ref_field="enrollment__class_group_ref_id",
            class_group_field="enrollment__class_group",
        )
        internships_qs = Internship.objects.filter(
            school_year=year,
            course_id__in=course_ids,
            archived_at__isnull=True,
        )

        blocking_assignment_exists = InternshipAssignment.objects.filter(
            enrollment_id=OuterRef("pk"),
            status__in=_blocking_assignment_statuses(),
        )
        students_without_assignment_qs = (
            enrollments_qs.annotate(has_assignment=Exists(blocking_assignment_exists))
            .filter(has_assignment=False)
            .order_by("course__name", "student_profile__user__email")
        )

        assignments_with_progress = assignments_qs.annotate(
            **assignment_progress_annotation_expressions(school_year_code=year.code)
        )

        def _student_label(enrollment):
            details = getattr(enrollment.student_profile, "details", None)
            student = enrollment.student_profile.user
            student_number = getattr(details, "student_number", "") or getattr(enrollment.student_profile, "student_number", "")
            if details and getattr(details, "full_name", ""):
                return normalize_student_display_name(details.full_name, email=student.email, process_number=student_number)
            name = normalize_student_display_name((student.get_full_name() or "").strip(), email=student.email, process_number=student_number)
            return name or student.email or "Aluno"

        pending_progress_preview = []
        near_completion_preview = []
        pending_progress_count = 0
        near_completion_count = 0

        for assignment in assignments_with_progress.filter(status=InternshipAssignment.STATUS_ACCEPTED).order_by(
            "internship__course__name",
            "enrollment__student_profile__user__email",
        ):
            required_minutes = int(assignment.internship.required_total_minutes or 0) or int(
                assignment.enrollment.required_total_minutes or 0
            )
            approved_minutes = int(getattr(assignment, "approved_minutes_progress", 0) or 0)
            if required_minutes <= 0:
                continue
            ratio = approved_minutes / required_minutes
            payload = {
                "assignment_id": str(assignment.id),
                "student_label": _student_label(assignment.enrollment),
                "student_email": assignment.enrollment.student_profile.user.email,
                "course_name": assignment.internship.course.name if assignment.internship.course else "",
                "internship_title": assignment.internship.title,
                "approved_minutes": approved_minutes,
                "required_minutes": required_minutes,
                "progress_ratio": round(ratio, 4),
            }
            if approved_minutes < required_minutes * 0.25:
                pending_progress_count += 1
                if len(pending_progress_preview) < preview_limit:
                    pending_progress_preview.append(payload)
            elif approved_minutes < required_minutes and approved_minutes >= required_minutes * 0.8:
                near_completion_count += 1
                if len(near_completion_preview) < preview_limit:
                    near_completion_preview.append(payload)

        course_student_counts = {
            row["course_id"]: row["total"] for row in enrollments_qs.values("course_id").annotate(total=Count("id"))
        }
        course_application_counts = {
            row["internship_offer__course_id"]: row["total"]
            for row in applications_qs.values("internship_offer__course_id").annotate(total=Count("id"))
        }
        course_active_assignment_counts = {
            row["enrollment__course_id"]: row["total"]
            for row in assignments_qs.filter(status=InternshipAssignment.STATUS_ACCEPTED)
            .values("enrollment__course_id")
            .annotate(total=Count("id"))
        }
        course_internship_counts = {
            row["course_id"]: row["total"] for row in internships_qs.values("course_id").annotate(total=Count("id"))
        }

        response = {
            "requires_scope": False,
            "message": "",
            "scope": {
                "school_year": year.code,
                "course_count": len(courses),
                "courses": courses,
                "has_operational_scope": bool(course_ids),
                "onboarding_interest": onboarding_interest,
            },
            "students": {
                "total": enrollments_qs.count(),
                "without_assignment": students_without_assignment_qs.count(),
                "with_active_assignment": assignments_qs.filter(status=InternshipAssignment.STATUS_ACCEPTED)
                .values("enrollment_id")
                .distinct()
                .count(),
                "with_completed_assignment": assignments_qs.filter(status=InternshipAssignment.STATUS_COMPLETED)
                .values("enrollment_id")
                .distinct()
                .count(),
            },
            "applications": {
                "total": applications_qs.count(),
                "applied": applications_qs.filter(status=CandidateApplication.STATUS_APPLIED).count(),
                "shortlisted": applications_qs.filter(status=CandidateApplication.STATUS_SHORTLISTED).count(),
                "rejected": applications_qs.filter(status=CandidateApplication.STATUS_REJECTED).count(),
                "withdrawn": applications_qs.filter(status=CandidateApplication.STATUS_WITHDRAWN).count(),
            },
            "assignments": {
                "proposed": assignments_qs.filter(status=InternshipAssignment.STATUS_PROPOSED).count(),
                "accepted": assignments_qs.filter(status=InternshipAssignment.STATUS_ACCEPTED).count(),
                "declined": assignments_qs.filter(status=InternshipAssignment.STATUS_DECLINED).count(),
                "cancelled": assignments_qs.filter(status=InternshipAssignment.STATUS_CANCELLED).count(),
                "completed": assignments_qs.filter(status=InternshipAssignment.STATUS_COMPLETED).count(),
            },
            "internships": {
                "total": internships_qs.count(),
                "with_candidates": internships_qs.filter(candidate_applications__school_year=year).distinct().count(),
                "with_assignments": internships_qs.filter(assignments__enrollment__school_year=year).distinct().count(),
                "active_companies_with_interns": CompanyProfile.objects.filter(
                    internships__school_year=year,
                    internships__course_id__in=course_ids,
                    internships__assignments__enrollment__school_year=year,
                    internships__assignments__status__in=[
                        InternshipAssignment.STATUS_ACCEPTED,
                        InternshipAssignment.STATUS_COMPLETED,
                    ],
                )
                .distinct()
                .count(),
            },
            "timesheets": {
                "assignments_with_pending_progress": pending_progress_count,
                "assignments_near_completion": near_completion_count,
                "completed_with_company_evaluation": assignments_qs.filter(
                    status=InternshipAssignment.STATUS_COMPLETED,
                    company_classification__isnull=False,
                ).count(),
            },
            "attention": {
                "students_without_assignment_count": students_without_assignment_qs.count(),
                "assignments_with_pending_progress_count": pending_progress_count,
                "assignments_near_completion_count": near_completion_count,
                "students_without_assignment_preview": [
                    {
                        "enrollment_id": enrollment.id,
                        "student_id": enrollment.student_profile.user_id,
                        "student_label": _student_label(enrollment),
                        "student_email": enrollment.student_profile.user.email,
                        "course_name": enrollment.course.name if enrollment.course else "",
                    }
                    for enrollment in students_without_assignment_qs[:preview_limit]
                ],
                "assignments_with_pending_progress_preview": pending_progress_preview,
                "assignments_near_completion_preview": near_completion_preview,
            },
            "by_course": [
                {
                    "course_id": course["id"],
                    "course_code": course["code"],
                    "course_name": course["name"],
                    "students_total": course_student_counts.get(course["id"], 0),
                    "applications_total": course_application_counts.get(course["id"], 0),
                    "active_assignments": course_active_assignment_counts.get(course["id"], 0),
                    "internships_total": course_internship_counts.get(course["id"], 0),
                }
                for course in courses
            ],
        }
        return Response(response)


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    @staticmethod
    def build_response_payload(user):
        company_name = None
        if hasattr(user, "company_profile"):
            company_name = user.company_profile.name or ""
        full_name = None
        if hasattr(user, "student_profile") and hasattr(user.student_profile, "details"):
            details = user.student_profile.details
            if details and details.full_name:
                process_number = details.student_number or user.student_profile.student_number
                full_name = normalize_student_display_name(details.full_name, email=user.email, process_number=process_number)
        if not full_name:
            process_number = ""
            if hasattr(user, "student_profile"):
                process_number = getattr(user.student_profile, "student_number", "") or extract_process_number(user.email)
            full_name = normalize_student_display_name(user.get_full_name(), email=user.email, process_number=process_number) or None
        # Embed informed-consent state so the frontend can decide whether to
        # show the adult blocking modal. Students always receive a
        # non-blocking payload here (see consents.services).
        from consents.services import build_user_consent_state

        return {
            "id": user.id,
            "email": user.email,
            "role": user.role,
            "effective_role": policy_roles.effective_role(user),
            "is_superuser": bool(user.is_superuser),
            "first_name": user.first_name,
            "last_name": user.last_name,
            "full_name": full_name,
            "company_name": company_name,
            "picture": user.picture,
            **build_me_identity_metadata(user),
            **build_user_consent_state(user),
        }

    def get(self, request):
        return Response(self.build_response_payload(request.user))


class ContextPreferenceView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = PreferredStaffContextSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)

        request.user.preferred_staff_context = serializer.validated_data["preferred_staff_context"]
        request.user.save(update_fields=["preferred_staff_context"])

        return Response(MeView.build_response_payload(request.user))


class ContextView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            year = get_active_school_year()
        except ActiveSchoolYearResolutionError as exc:
            return Response(
                {
                    "active_school_year": None,
                    "has_active_school_year": False,
                    "requires_setup": True,
                    "setup_message": str(exc),
                }
            )

        return Response(
            {
                "active_school_year": {
                    "id": year.id,
                    "code": year.code,
                    "starts_on": year.starts_on,
                    "ends_on": year.ends_on,
                    "status": year.status,
                },
                "has_active_school_year": True,
                "requires_setup": False,
            }
        )


from .school_years import (  # noqa: E402,F401
    PlatformAdminSchoolYearActivateView,
    PlatformAdminSchoolYearCloseView,
    PlatformAdminSchoolYearDetailView,
    PlatformAdminSchoolYearListCreateView,
    SchoolYearListView,
)


class PlatformAdminListView(APIView):
    permission_classes = [CanManagePlatformAdmins]

    def get(self, request):
        users = User.objects.filter(role="platform_admin").order_by("email")
        results = []
        for user in users:
            display_name = (user.get_full_name() or "").strip() or user.email
            results.append(
                {
                    "id": user.id,
                    "name": display_name,
                    "email": user.email,
                    "role": user.role,
                }
            )
        return Response(results)


class PlatformAdminSuperDirectorListView(APIView):
    permission_classes = [CanManagePlatformAdmins]

    def get(self, request):
        now = timezone.now()
        users = User.objects.filter(role="super_director").order_by("email")
        pending_invites_qs = (
            Invitation.objects.filter(
                Q(target_role="super_director") | Q(role="super_director"),
                accepted=False,
                revoked_at__isnull=True,
            )
            .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
            .select_related("created_by")
            .order_by("-created_at")
        )
        user_rows = [
            {
                "id": user.id,
                "name": (user.get_full_name() or "").strip() or user.email,
                "email": user.email,
                "role": user.role,
            }
            for user in users
        ]
        pending_rows = [
            {
                "id": invite.id,
                "email": invite.email,
                "created_at": invite.created_at,
                "expires_at": invite.expires_at,
                "created_by_email": invite.created_by.email if invite.created_by else "",
            }
            for invite in pending_invites_qs
        ]
        return Response({"users": user_rows, "pending_invites": pending_rows})


class PlatformAdminSuperDirectorGrantView(DisableThrottlingMixin, APIView):
    permission_classes = [CanManagePlatformAdmins]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "admin_role_change"

    def post(self, request):
        if (request.data.get("confirm") or "").strip().upper() != "CONFIRMAR":
            return Response(
                {"detail": "Confirmação inválida. Envie confirm='CONFIRMAR'."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        user_id = request.data.get("user_id")
        if not user_id:
            return Response({"detail": "user_id é obrigatório."}, status=status.HTTP_400_BAD_REQUEST)
        target = User.objects.filter(pk=user_id).first()
        if not target:
            return Response({"detail": "Utilizador não encontrado."}, status=status.HTTP_404_NOT_FOUND)
        if target.role == "super_director":
            return Response({"detail": "Utilizador já é super_director."}, status=status.HTTP_200_OK)
        if target.role in {"company", "student", "platform_admin"}:
            return Response(
                {"detail": "Este utilizador não pode ser promovido para super_director por este fluxo."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        previous_role = target.role
        target.role = "super_director"
        target.save(update_fields=["role"])
        DirectorProfile.objects.get_or_create(user=target)

        domain_audit.log(
            "super_director_granted",
            actor=request.user,
            entity=target,
            metadata={
                "target_user_id": target.id,
                "from_role": previous_role,
                "to_role": "super_director",
            },
        )
        domain_audit.log(
            "super_director_promoted",
            actor=request.user,
            entity=target,
            metadata={
                "target_user_id": target.id,
                "from_role": previous_role,
                "to_role": "super_director",
            },
        )

        return Response(
            {
                "detail": "Permissão de super_director atribuída com sucesso.",
                "user": {
                    "id": target.id,
                    "name": (target.get_full_name() or "").strip() or target.email,
                    "email": target.email,
                    "role": target.role,
                },
            }
        )


class PlatformAdminSuperDirectorInviteView(APIView):
    permission_classes = [CanManagePlatformAdmins]

    def post(self, request):
        email = normalize_email_for_target_role(request.data.get("email"), "super_director")
        if not email:
            return Response({"detail": "Email é obrigatório."}, status=status.HTTP_400_BAD_REQUEST)
        valid_email, error_code, message = validate_email_for_target_role(email, "super_director")
        if not valid_email:
            return Response(
                {"detail": message, "code": error_code or "invalid_email_pattern_for_role"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if User.objects.filter(email__iexact=email).exists():
            return Response({"detail": "Já existe uma conta com este email."}, status=status.HTTP_409_CONFLICT)
        if get_active_invitation_for_email(email, ["super_director"]):
            return Response({"detail": "Já existe um convite ativo para este email."}, status=status.HTTP_409_CONFLICT)

        invitation = Invitation.objects.create(
            email=email,
            role="super_director",
            target_role="super_director",
            created_by=request.user,
        )
        send_invitation_email(invitation.email, invitation.token, invitation.target_role or invitation.role)
        domain_audit.log(
            "super_director_invited",
            actor=request.user,
            entity=invitation,
            metadata={
                "invite_id": invitation.id,
                "invited_email": invitation.email,
                "target_role": invitation.target_role or invitation.role,
            },
        )
        return Response(
            {
                "detail": "Convite enviado com sucesso.",
                "invite": {
                    "id": invitation.id,
                    "email": invitation.email,
                    "created_at": invitation.created_at,
                    "expires_at": invitation.expires_at,
                },
            },
            status=status.HTTP_201_CREATED,
        )


class PlatformAdminSuperDirectorPromoteAliasView(PlatformAdminSuperDirectorGrantView):
    """Compatibility alias for the explicit promote endpoint."""


class PlatformAdminSuperDirectorInviteAliasView(PlatformAdminSuperDirectorInviteView):
    """Compatibility alias for the explicit invite endpoint."""


class PlatformAdminGrantView(DisableThrottlingMixin, APIView):
    permission_classes = [CanManagePlatformAdmins]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "admin_role_change"

    def post(self, request):
        if (request.data.get("confirm") or "").strip().upper() != "CONFIRMAR":
            return Response(
                {"detail": "Confirmação inválida. Envie confirm='CONFIRMAR'."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        user_id = request.data.get("user_id")
        if not user_id:
            return Response({"detail": "user_id é obrigatório."}, status=status.HTTP_400_BAD_REQUEST)
        target = User.objects.filter(pk=user_id).first()
        if not target:
            return Response({"detail": "Utilizador não encontrado."}, status=status.HTTP_404_NOT_FOUND)
        if target.role == "platform_admin":
            return Response({"detail": "Utilizador já é platform_admin."}, status=status.HTTP_200_OK)

        previous_role = target.role
        target.role = "platform_admin"
        target.save(update_fields=["role"])

        domain_audit.log(
            "platform_admin_granted",
            actor=request.user,
            entity=target,
            metadata={
                "target_user_id": target.id,
                "from_role": previous_role,
                "to_role": "platform_admin",
            },
        )

        return Response(
            {
                "detail": "Permissão de platform_admin atribuída com sucesso.",
                "user": {
                    "id": target.id,
                    "name": (target.get_full_name() or "").strip() or target.email,
                    "email": target.email,
                    "role": target.role,
                },
            }
        )


class PlatformAdminRevokeView(DisableThrottlingMixin, APIView):
    permission_classes = [CanManagePlatformAdmins]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "admin_role_change"

    def post(self, request):
        if (request.data.get("confirm") or "").strip().upper() != "CONFIRMAR":
            return Response(
                {"detail": "Confirmação inválida. Envie confirm='CONFIRMAR'."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        user_id = request.data.get("user_id")
        if not user_id:
            return Response({"detail": "user_id é obrigatório."}, status=status.HTTP_400_BAD_REQUEST)
        target = User.objects.filter(pk=user_id).first()
        if not target:
            return Response({"detail": "Utilizador não encontrado."}, status=status.HTTP_404_NOT_FOUND)
        if target.role != "platform_admin":
            return Response({"detail": "Utilizador não é platform_admin."}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            locked = User.objects.select_for_update().get(pk=target.pk)
            if locked.role != "platform_admin":
                return Response({"detail": "Utilizador não é platform_admin."}, status=status.HTTP_400_BAD_REQUEST)
            total_admins = User.objects.select_for_update().filter(role="platform_admin").count()
            if total_admins <= 1:
                return Response(
                    {"detail": "Não é permitido remover o último platform_admin do sistema."},
                    status=status.HTTP_409_CONFLICT,
                )
            locked.role = "director"
            locked.save(update_fields=["role"])

        domain_audit.log(
            "platform_admin_revoked",
            actor=request.user,
            entity=target,
            metadata={
                "target_user_id": target.id,
                "from_role": "platform_admin",
                "to_role": "director",
            },
        )

        return Response(
            {
                "detail": "Permissão de platform_admin removida com sucesso.",
                "user": {
                    "id": target.id,
                    "name": (target.get_full_name() or "").strip() or target.email,
                    "email": target.email,
                    "role": "director",
                },
            }
        )


class UserSearchView(APIView):
    permission_classes = [CanManagePlatformAdmins]

    def get(self, request):
        query = (request.query_params.get("q") or "").strip()
        if len(query) < 2:
            return Response([])
        qs = (
            User.objects.filter(
                Q(email__icontains=query)
                | Q(first_name__icontains=query)
                | Q(last_name__icontains=query)
            )
            .order_by("email")[:20]
        )
        results = []
        for user in qs:
            full_name = (user.get_full_name() or "").strip() or user.email
            results.append(
                {
                    "id": user.id,
                    "full_name": full_name,
                    "email": user.email,
                    "role": user.role,
                }
            )
        return Response(results)


class DomainEventListView(ListAPIView):
    permission_classes = [CanManagePlatformAdmins]
    serializer_class = DomainEventSerializer
    pagination_class = DefaultPagination

    def get_queryset(self):
        qs = DomainEvent.objects.select_related("actor", "scope_school_year", "scope_course").order_by("-occurred_at")
        params = self.request.query_params

        event_type = (params.get("event_type") or "").strip()
        if event_type:
            qs = qs.filter(event_type__icontains=event_type)

        actor = (params.get("actor") or "").strip()
        if actor:
            if actor.isdigit():
                qs = qs.filter(actor_id=int(actor))
            else:
                qs = qs.filter(
                    Q(actor__email__icontains=actor)
                    | Q(actor__first_name__icontains=actor)
                    | Q(actor__last_name__icontains=actor)
                    | Q(actor__username__icontains=actor)
                )

        entity_type = (params.get("entity_type") or "").strip()
        if entity_type:
            qs = qs.filter(entity_type__icontains=entity_type)

        school_year = (params.get("school_year") or "").strip()
        if school_year:
            if school_year.isdigit():
                qs = qs.filter(scope_school_year_id=int(school_year))
            else:
                qs = qs.filter(scope_school_year__code__iexact=school_year)

        course = (params.get("course") or "").strip()
        if course:
            if course.isdigit():
                qs = qs.filter(scope_course_id=int(course))
            else:
                qs = qs.filter(Q(scope_course__code__icontains=course) | Q(scope_course__name__icontains=course))

        date_from = (params.get("date_from") or "").strip()
        if date_from:
            parsed_dt = parse_datetime(date_from)
            parsed_date = parse_date(date_from)
            if parsed_dt:
                qs = qs.filter(occurred_at__gte=parsed_dt)
            elif parsed_date:
                qs = qs.filter(occurred_at__date__gte=parsed_date)

        date_to = (params.get("date_to") or "").strip()
        if date_to:
            parsed_dt = parse_datetime(date_to)
            parsed_date = parse_date(date_to)
            if parsed_dt:
                qs = qs.filter(occurred_at__lte=parsed_dt)
            elif parsed_date:
                qs = qs.filter(occurred_at__date__lte=parsed_date)

        search = (params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(event_type__icontains=search)
                | Q(actor__email__icontains=search)
                | Q(actor__first_name__icontains=search)
                | Q(actor__last_name__icontains=search)
                | Q(entity_type__icontains=search)
                | Q(entity_id__icontains=search)
            )

        ordering = (params.get("ordering") or "").strip()
        allowed_ordering = {"occurred_at", "-occurred_at", "event_type", "-event_type", "entity_type", "-entity_type"}
        if ordering in allowed_ordering:
            qs = qs.order_by(ordering, "-id")
        return qs


class InstitutionProfileView(APIView):
    def get_permissions(self):
        if self.request.method in ("PATCH", "PUT"):
            return [CanManagePlatformAdmins()]
        return [AllowAny()]

    def get(self, request):
        profile = InstitutionProfile.get_solo()
        serializer = InstitutionProfileSerializer(profile)
        return Response(serializer.data)

    def patch(self, request):
        profile = InstitutionProfile.get_solo()
        serializer = InstitutionProfileSerializer(profile, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()

        domain_audit.log(
            "institution_profile_updated",
            actor=request.user,
            entity=profile,
            metadata={
                "institution_name": serializer.instance.institution_name,
                "institutional_email": serializer.instance.institutional_email,
                "website": serializer.instance.website,
            },
        )

        return Response(serializer.data)


class UserProfileView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        company_status = None
        if hasattr(user, "company_profile"):
            profile_type = "company"
            company_status = user.company_profile.status
        elif hasattr(user, "student_profile"):
            profile_type = "student"
        elif hasattr(user, "director_profile"):
            profile_type = "director"
        else:
            profile_type = None

        return Response({
            "email": user.email,
            "role": user.role,
            "effective_role": policy_roles.effective_role(user),
            "first_name": user.first_name,
            "last_name": user.last_name,
            "profile_type": profile_type,
            "company_status": company_status,
        })


# Domain submodules split out of this package. Re-exported so existing
# ``from users.views import X`` imports keep working unchanged.
from users.views.notifications import (  # noqa: E402,F401
    NotificationDeleteReadView,
    NotificationDeleteView,
    NotificationListView,
    NotificationMarkAllReadView,
    NotificationMarkReadView,
    NotificationUnreadCountView,
)
