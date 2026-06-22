import logging
from datetime import timedelta
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.models import update_last_login
from django.core.exceptions import ValidationError
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.exceptions import TokenError

from core.policies import roles as policy_roles
from core.security.account_lockout import (
    clear_attempts as lockout_clear_attempts,
    is_locked_out as lockout_is_locked_out,
    register_failed_attempt as lockout_register_failure,
)
from users.auth_utils import (
    get_refresh_cookie_settings,
    set_xsrf_cookie,
    clear_xsrf_cookie,
    require_xsrf_token,
    get_active_invitation_for_email,
    is_school_domain,
)
from users.models import (
    Invitation,
    InvitationCourse,
    User,
    CompanyProfile,
    CompanyCourse,
    Course,
    PasswordResetToken,
)
from users.throttles import (
    CompanyLoginThrottle,
    CompanyRefreshThrottle,
    CompanyPasswordResetThrottle,
    CompanyDataLookupThrottle,
    CompanyPasswordResetConfirmThrottle,
)
from django.db import IntegrityError, transaction
from users.utils.send_invitation_email import send_invitation_email
from users.utils.notifications import COMPANY_INVITE_SIGNUP_PENDING, dispatch_notification
from users.company_signup import CompanyRegisterSerializer
from users.services.company_data_lookup import (
    CompanyDataProviderDisabled,
    CompanyDataProviderInvalidResponse,
    CompanyDataProviderNotFound,
    CompanyDataProviderUnavailable,
    build_company_lookup_meta,
    lookup_company_data,
    sanitize_company_data_origin,
)
from users.services.password_reset import send_company_password_reset
from users.services.company_preferences import normalize_requested_course_ids, validate_requested_course_ids
from users.services.email_identity import email_conflict, get_unique_user_by_email
from users.utils.login_events import record_login_event
from users.utils.request_meta import get_client_ip
from users.utils.school_years import ActiveSchoolYearResolutionError, get_active_school_year
from users.permissions import IsCompany, IsDirectorOrSuperDirector, CanInviteCompanies
from core import policies as policy
from users.services.acting_context import DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT, get_request_acting_context
from users.utils.logging import maybe_add_token_prefix
from users.utils.nif_validation import validate_portuguese_nif


REFRESH_COOKIE_NAME = "refresh_token"
REFRESH_COOKIE_PATH = "/api/auth/refresh/"
logger = logging.getLogger(__name__)
DEV_SCHOOL_PASSWORD_ROLES = {"student", "director", "super_director"}
BUSINESS_AUTH_ROLES = {"company", "company_tutor"}


def _mask_email(email: str) -> str:
    if not email or "@" not in email:
        return email or ""
    local, domain = email.split("@", 1)
    if not local:
        return f"***@{domain}"
    return f"{local[0]}***@{domain}"


def _client_ip(request):
    return get_client_ip(request)


def _duplicate_email_response(email: str):
    return Response(
        {
            "detail": "Existem múltiplas contas com este email. É necessária revisão manual antes de continuar.",
            "code": "duplicate_email_manual_review_required",
            "email": _mask_email(email),
        },
        status=status.HTTP_409_CONFLICT,
    )


def _can_manage_legacy_company_invites(request) -> bool:
    """
    Legacy company invites stay behind the feature flag, but a plain
    super_director must be able to operate them without requiring is_staff.
    """
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return False
    if user.is_staff:
        return True
    return get_request_acting_context(request, user) in {DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT}


def _company_legacy_invites_enabled() -> bool:
    return bool(
        getattr(settings, "LEGACY_COMPANY_INVITES_ENABLED", False)
        or getattr(settings, "LEGACY_INVITES_ENABLED", False)
    )


def _merge_requested_company_courses(profile, course_ids):
    if not course_ids:
        return False
    merged_ids = sorted(set(normalize_requested_course_ids(getattr(profile, "requested_course_ids", []))) | set(course_ids))
    if merged_ids == list(getattr(profile, "requested_course_ids", []) or []):
        return False
    profile.requested_course_ids = merged_ids
    profile.save(update_fields=["requested_course_ids", "updated_at"])
    return True


def _blacklist_user_refresh_tokens(user):
    try:
        from rest_framework_simplejwt.token_blacklist.models import OutstandingToken, BlacklistedToken
    except Exception:
        return 0

    total = 0
    for token in OutstandingToken.objects.filter(user=user):
        _, created = BlacklistedToken.objects.get_or_create(token=token)
        if created:
            total += 1
    return total


def set_refresh_cookie(response, refresh_token: str):
    opts = get_refresh_cookie_settings()
    response.set_cookie(
        REFRESH_COOKIE_NAME,
        refresh_token,
        httponly=True,
        secure=opts["secure"],
        samesite=opts["samesite"],
        max_age=opts["max_age"],
        path=REFRESH_COOKIE_PATH,
    )


def clear_refresh_cookie(response):
    opts = get_refresh_cookie_settings()
    response.delete_cookie(
        REFRESH_COOKIE_NAME,
        path=REFRESH_COOKIE_PATH,
        samesite=opts["samesite"],
    )


def set_auth_cookies(response, refresh_token: str, xsrf_token: str | None = None):
    set_refresh_cookie(response, refresh_token)
    return set_xsrf_cookie(response, xsrf_token)


def clear_auth_cookies(response):
    clear_refresh_cookie(response)
    clear_xsrf_cookie(response)


class CompanyLoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [CompanyLoginThrottle]

    def post(self, request):
        email = request.data.get("email", "").lower().strip()
        password = request.data.get("password")
        if not email or not password:
            record_login_event(
                request,
                None,
                method="password",
                success=False,
                failure_reason="MISSING_FIELDS",
                source="company_login",
            )
            logger.info(
                "company_login_failed",
                extra={
                    "event": "company_login_failed",
                    "reason": "MISSING_FIELDS",
                    "email": _mask_email(email),
                    "ip": _client_ip(request),
                },
            )
            return Response(
                {"detail": "Email e password são obrigatórios."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Account lockout gate: runs BEFORE bcrypt so a locked account doesn't
        # leak timing info and to save CPU under brute-force load. The error
        # response is intentionally identical to "user not found" / "wrong
        # password" so an attacker can't tell which state they're in.
        if lockout_is_locked_out(email):
            record_login_event(
                request,
                None,
                method="password",
                success=False,
                failure_reason="ACCOUNT_LOCKED",
                source="company_login",
            )
            logger.warning(
                "company_login_locked_out",
                extra={
                    "event": "company_login_locked_out",
                    "email": _mask_email(email),
                    "ip": _client_ip(request),
                },
            )
            return Response({"detail": "Credenciais inválidas."}, status=status.HTTP_401_UNAUTHORIZED)

        if email_conflict(email):
            lockout_register_failure(email, request=request)
            record_login_event(
                request,
                None,
                method="password",
                success=False,
                failure_reason="DUPLICATE_EMAIL",
                source="company_login",
            )
            logger.info(
                "company_login_failed",
                extra={
                    "event": "company_login_failed",
                    "reason": "DUPLICATE_EMAIL",
                    "email": _mask_email(email),
                    "ip": _client_ip(request),
                },
            )
            return Response({"detail": "Credenciais inválidas."}, status=status.HTTP_401_UNAUTHORIZED)

        user = get_unique_user_by_email(email)
        if not user:
            # Count this towards the lockout: counting only real users would
            # create a side-channel where unknown emails respond differently
            # under load. Same email → same counter, regardless of existence.
            lockout_register_failure(email, request=request)
            record_login_event(
                request,
                None,
                method="password",
                success=False,
                failure_reason="USER_NOT_FOUND",
                source="company_login",
            )
            logger.info(
                "company_login_failed",
                extra={
                    "event": "company_login_failed",
                    "reason": "USER_NOT_FOUND",
                    "email": _mask_email(email),
                    "ip": _client_ip(request),
                },
            )
            return Response({"detail": "Credenciais inválidas."}, status=status.HTTP_401_UNAUTHORIZED)

        if user.role not in BUSINESS_AUTH_ROLES:
            lockout_register_failure(email, request=request)
            record_login_event(
                request,
                user,
                method="password",
                success=False,
                failure_reason="WRONG_ROLE",
                source="company_login",
            )
            logger.info(
                "company_login_failed",
                extra={
                    "event": "company_login_failed",
                    "reason": "WRONG_ROLE",
                    "email": _mask_email(email),
                    "ip": _client_ip(request),
                },
            )
            return Response(
                {"detail": "Credenciais inválidas."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        if not user.check_password(password):
            lockout_register_failure(email, request=request)
            record_login_event(
                request,
                user,
                method="password",
                success=False,
                failure_reason="INVALID_CREDENTIALS",
                source="company_login",
            )
            logger.info(
                "company_login_failed",
                extra={
                    "event": "company_login_failed",
                    "reason": "INVALID_CREDENTIALS",
                    "email": _mask_email(email),
                    "ip": _client_ip(request),
                },
            )
            return Response({"detail": "Credenciais inválidas."}, status=status.HTTP_401_UNAUTHORIZED)

        # Inactive tutors must not be allowed in — reject after password check
        # so the error message is indistinguishable from an invalid credential.
        if policy_roles.is_company_tutor(user):
            tutor_profile = getattr(user, "company_tutor", None)
            if tutor_profile is not None and not tutor_profile.is_active:
                record_login_event(
                    request,
                    user,
                    method="password",
                    success=False,
                    failure_reason="TUTOR_INACTIVE",
                    source="company_login",
                )
                return Response({"detail": "Credenciais inválidas."}, status=status.HTTP_401_UNAUTHORIZED)

        # Successful authentication — reset failure counter so a legitimate
        # user typing their password wrong twice doesn't accumulate state.
        lockout_clear_attempts(email)
        refresh = RefreshToken.for_user(user)
        refresh['original_iat'] = int(timezone.now().timestamp())
        access = refresh.access_token
        update_last_login(None, user)
        record_login_event(
            request,
            user,
            method="password",
            success=True,
            source="company_login",
        )

        company_profile = policy_roles.resolve_company_profile_for_user(user)
        data = {
            "access": str(access),
            "user": {
                "id": user.id,
                "email": user.email,
                "role": user.role,
                "effective_role": policy_roles.effective_role(user),
                "is_superuser": bool(user.is_superuser),
                "first_name": user.first_name,
                "last_name": user.last_name,
                "company_name": getattr(company_profile, "name", "") if company_profile else "",
            },
        }
        response = Response(data, status=status.HTTP_200_OK)
        xsrf = set_auth_cookies(response, str(refresh))
        logger.info(
            "company_login_success",
            extra={
                "event": "company_login_success",
                "user_id": user.id,
                "email": _mask_email(email),
                "ip": _client_ip(request),
                "xsrf_set": bool(xsrf),
            },
        )
        return response


class DevSchoolLoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [CompanyLoginThrottle]

    def post(self, request):
        if not getattr(settings, "ALLOW_DEV_PASSWORD_LOGIN", False):
            return Response(
                {"detail": "Password login for school users is disabled."},
                status=status.HTTP_403_FORBIDDEN,
            )

        email = request.data.get("email", "").lower().strip()
        password = request.data.get("password")
        if not email or not password:
            record_login_event(
                request,
                None,
                method="password",
                success=False,
                failure_reason="MISSING_FIELDS",
                source="dev_school_login",
            )
            return Response(
                {"detail": "Email e password são obrigatórios."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Account lockout gate — see CompanyLoginView for the rationale.
        if lockout_is_locked_out(email):
            record_login_event(
                request,
                None,
                method="password",
                success=False,
                failure_reason="ACCOUNT_LOCKED",
                source="dev_school_login",
            )
            logger.warning(
                "dev_school_login_locked_out",
                extra={
                    "event": "dev_school_login_locked_out",
                    "email": _mask_email(email),
                    "ip": _client_ip(request),
                },
            )
            return Response({"detail": "Credenciais inválidas."}, status=status.HTTP_401_UNAUTHORIZED)

        if email_conflict(email):
            lockout_register_failure(email, request=request)
            record_login_event(
                request,
                None,
                method="password",
                success=False,
                failure_reason="DUPLICATE_EMAIL",
                source="dev_school_login",
            )
            return Response({"detail": "Credenciais inválidas."}, status=status.HTTP_401_UNAUTHORIZED)

        user = get_unique_user_by_email(email)
        if not user:
            lockout_register_failure(email, request=request)
            record_login_event(
                request,
                None,
                method="password",
                success=False,
                failure_reason="USER_NOT_FOUND",
                source="dev_school_login",
            )
            return Response({"detail": "Credenciais inválidas."}, status=status.HTTP_401_UNAUTHORIZED)

        if user.role not in DEV_SCHOOL_PASSWORD_ROLES or not is_school_domain(user.email):
            lockout_register_failure(email, request=request)
            record_login_event(
                request,
                user,
                method="password",
                success=False,
                failure_reason="ROLE_NOT_ALLOWED",
                source="dev_school_login",
            )
            return Response(
                {"detail": "Credenciais inválidas."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        if not user.check_password(password):
            lockout_register_failure(email, request=request)
            record_login_event(
                request,
                user,
                method="password",
                success=False,
                failure_reason="INVALID_CREDENTIALS",
                source="dev_school_login",
            )
            return Response({"detail": "Credenciais inválidas."}, status=status.HTTP_401_UNAUTHORIZED)

        lockout_clear_attempts(email)
        refresh = RefreshToken.for_user(user)
        refresh['original_iat'] = int(timezone.now().timestamp())
        access = refresh.access_token
        update_last_login(None, user)
        record_login_event(
            request,
            user,
            method="password",
            success=True,
            source="dev_school_login",
        )

        response = Response(
            {
                "access": str(access),
                "user": {
                    "id": user.id,
                    "email": user.email,
                    "role": user.role,
                    "effective_role": policy_roles.effective_role(user),
                    "is_superuser": bool(user.is_superuser),
                    "first_name": user.first_name,
                    "last_name": user.last_name,
                    "picture": user.picture,
                },
            },
            status=status.HTTP_200_OK,
        )
        set_auth_cookies(response, str(refresh))
        return response


class CookieTokenRefreshView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [CompanyRefreshThrottle]

    def post(self, request):
        try:
            xsrf_token = require_xsrf_token(request)
        except PermissionDenied as exc:
            logger.info(
                "company_refresh_failed",
                extra={
                    "event": "company_refresh_failed",
                    "reason": "XSRF_MISSING",
                    "ip": _client_ip(request),
                },
            )
            raise exc

        user_id = None
        raw_refresh = request.COOKIES.get(REFRESH_COOKIE_NAME) or request.data.get("refresh")
        if not raw_refresh:
            logger.info(
                "company_refresh_failed",
                extra={
                    "event": "company_refresh_failed",
                    "reason": "REFRESH_MISSING",
                    "ip": _client_ip(request),
                },
            )
            return Response({"detail": "Token de refresh em falta."}, status=status.HTTP_401_UNAUTHORIZED)

        # Company refresh remains available before approval. Operational
        # endpoints keep their own approval and annual-activation checks.
        try:
            token_obj = RefreshToken(raw_refresh)
            user_id = token_obj.get("user_id")
            original_iat = token_obj.get("original_iat")
            if original_iat is not None:
                age_seconds = int(timezone.now().timestamp()) - int(original_iat)
                if age_seconds > 7 * 24 * 3600:
                    logger.info(
                        "company_refresh_failed",
                        extra={
                            "event": "company_refresh_failed",
                            "reason": "SESSION_ABSOLUTE_TIMEOUT",
                            "user_id": user_id,
                            "ip": _client_ip(request),
                        },
                    )
                    return Response(
                        {"detail": "Sessão expirada. Por favor inicie sessão novamente."},
                        status=status.HTTP_401_UNAUTHORIZED,
                    )
        except TokenError as exc:
            logger.info(
                "company_refresh_failed",
                extra={
                    "event": "company_refresh_failed",
                    "reason": "TOKEN_ERROR",
                    "ip": _client_ip(request),
                },
            )
            return Response({"detail": str(exc)}, status=status.HTTP_401_UNAUTHORIZED)
        # Revoke sessions for inactive tutors immediately on refresh attempt.
        if user_id is not None:
            refresh_user = User.objects.filter(id=user_id, role="company_tutor").select_related("company_tutor").first()
            if refresh_user is not None:
                tutor_profile = getattr(refresh_user, "company_tutor", None)
                if tutor_profile is not None and not tutor_profile.is_active:
                    return Response({"detail": "Sessão expirada. Por favor inicie sessão novamente."}, status=status.HTTP_401_UNAUTHORIZED)

        serializer = TokenRefreshSerializer(data={"refresh": raw_refresh})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        access = data.get("access")
        response = Response({"access": access}, status=status.HTTP_200_OK)

        new_refresh = data.get("refresh")
        if new_refresh:
            set_auth_cookies(response, new_refresh, xsrf_token)
        else:
            set_xsrf_cookie(response, xsrf_token)
        logger.info(
            "company_refresh_success",
            extra={
                "event": "company_refresh_success",
                "user_id": user_id,
                "ip": _client_ip(request),
            },
        )
        return response


class LogoutView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        try:
            require_xsrf_token(request)
        except PermissionDenied as exc:
            logger.info(
                "company_logout",
                extra={
                    "event": "company_logout",
                    "reason": "XSRF_MISSING",
                    "ip": _client_ip(request),
                },
            )
            raise exc
        user_id = None
        raw_refresh = request.COOKIES.get(REFRESH_COOKIE_NAME)
        if raw_refresh:
            try:
                token = RefreshToken(raw_refresh)
                user_id = token.get("user_id")
                token.blacklist()
            except Exception:
                pass

        response = Response({"detail": "Sessão terminada."}, status=status.HTTP_200_OK)
        clear_auth_cookies(response)
        logger.info(
            "company_logout",
            extra={
                "event": "company_logout",
                "user_id": user_id,
                "ip": _client_ip(request),
            },
        )
        return response


class CompanyMeView(APIView):
    permission_classes = [IsCompany]

    def get(self, request):
        user = request.user
        profile = getattr(user, "company_profile", None)
        status_value = getattr(profile, "status", None)
        return Response(
            {
                "id": user.id,
                "email": user.email,
                "role": user.role,
                "status": status_value,
                "nome_empresa": getattr(profile, "nome_empresa", ""),
            }
        )


class CompanyDataLookupView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [CompanyDataLookupThrottle]

    def post(self, request):
        nif = request.data.get("nif", "")
        try:
            validate_portuguese_nif(nif)
        except ValidationError as exc:
            detail = exc.messages[0] if getattr(exc, "messages", None) else str(exc)
            return Response({"detail": detail, "code": "invalid_nif"}, status=status.HTTP_400_BAD_REQUEST)

        cache_key = f"nif_lookup:{validate_portuguese_nif(nif)}"
        cached = cache.get(cache_key)
        if cached:
            return Response({"lookup": cached}, status=status.HTTP_200_OK)

        try:
            result = lookup_company_data(nif)
        except CompanyDataProviderDisabled:
            return Response(
                {"detail": "Lookup automático indisponível. Pode continuar manualmente.", "code": "provider_unavailable"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except CompanyDataProviderNotFound:
            return Response(
                {"detail": "Não foram encontrados dados para este NIF.", "code": "company_not_found"},
                status=status.HTTP_404_NOT_FOUND,
            )
        except CompanyDataProviderUnavailable:
            return Response(
                {"detail": "Serviço de lookup indisponível. Pode continuar manualmente.", "code": "provider_unavailable"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except CompanyDataProviderInvalidResponse:
            return Response(
                {"detail": "Não foi possível interpretar a resposta do serviço externo.", "code": "provider_invalid_response"},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        payload = result.to_dict()
        cache.set(cache_key, payload, timeout=300)
        return Response({"lookup": payload}, status=status.HTTP_200_OK)


class CompanyOnboardingOptionsView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        try:
            active_school_year = get_active_school_year()
            active_school_year_code = active_school_year.code
        except ActiveSchoolYearResolutionError:
            active_school_year_code = ""

        courses = list(
            Course.objects.filter(active=True)
            .order_by("name")
            .values("id", "name", "code")
        )
        return Response(
            {
                "active_school_year": active_school_year_code,
                "courses": courses,
            },
            status=status.HTTP_200_OK,
        )


class CompanyInvitationCreateView(APIView):
    permission_classes = [CanInviteCompanies]

    def post(self, request):
        logger.warning(
            "legacy_invitation_create_attempt",
            extra={
                "event": "legacy_invitation_create_attempt",
                "email": _mask_email(request.data.get("email", "")),
                "target_role": "company",
                "created_by": request.user.id if request.user and request.user.is_authenticated else None,
            },
        )
        if not _company_legacy_invites_enabled():
            return Response(
                {
                    "detail": "Os convites diretos a empresas não estão disponíveis neste momento.",
                    "code": "company_invites_disabled",
                },
                status=status.HTTP_410_GONE,
            )
        if not _can_manage_legacy_company_invites(request):
            return Response(
                {
                    "detail": "Não tem permissões para convidar empresas diretamente.",
                    "code": "not_allowed_for_role",
                },
                status=status.HTTP_403_FORBIDDEN,
            )
        email = request.data.get("email", "").strip().lower()
        raw_courses = request.data.get("courses")
        if not email:
            return Response({"detail": "Email é obrigatório."}, status=status.HTTP_400_BAD_REQUEST)

        if raw_courses is not None and not isinstance(raw_courses, list):
            return Response({"detail": "Cursos inválidos."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            active_school_year = get_active_school_year()
        except ActiveSchoolYearResolutionError:
            return Response(
                {
                    "detail": "Não existe um ano letivo ativo. Ative primeiro um ano letivo.",
                    "code": "active_school_year_required",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        acting_context = get_request_acting_context(request, request.user)
        director_course_ids = (
            policy.director_course_ids(
                request.user,
                school_year=active_school_year.code,
                request=request,
            )
            if acting_context == DIRECTOR_CONTEXT
            else None
        )
        try:
            course_ids = [int(cid) for cid in raw_courses] if raw_courses else []
        except (TypeError, ValueError):
            return Response({"detail": "Cursos inválidos."}, status=status.HTTP_400_BAD_REQUEST)
        if director_course_ids is not None:
            if not course_ids:
                course_ids = list(director_course_ids)
                if not course_ids:
                    return Response(
                        {"detail": "Sem cursos atribuídos ao Diretor de Curso."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
            else:
                invalid = [
                    cid
                    for cid in course_ids
                    if not policy.can_manage_course(
                        request.user,
                        cid,
                        school_year=active_school_year.code,
                        request=request,
                    )
                ]
                if invalid:
                    return Response({"detail": "Curso fora do âmbito do Diretor de Curso."}, status=status.HTTP_403_FORBIDDEN)
        elif acting_context == SUPER_DIRECTOR_CONTEXT and course_ids:
            invalid = [
                cid
                for cid in course_ids
                if not policy.can_manage_course(
                    request.user,
                    cid,
                    school_year=active_school_year.code,
                    request=request,
                )
            ]
            if invalid:
                return Response({"detail": "Curso fora do âmbito do super diretor."}, status=status.HTTP_403_FORBIDDEN)

        company_profile = CompanyProfile.objects.filter(company_email__iexact=email).first()
        if company_profile:
            detail = "Empresa já existe."
            code = "company_already_exists"
            if course_ids:
                courses = Course.objects.filter(id__in=course_ids, active=True)
                found_ids = set(courses.values_list("id", flat=True))
                if found_ids != set(course_ids):
                    return Response({"detail": "Cursos inválidos."}, status=status.HTTP_400_BAD_REQUEST)
                _merge_requested_company_courses(company_profile, course_ids)
                detail = "Empresa já existe. Preferências atualizadas."
                code = "company_preferences_updated"
            return Response({"detail": detail, "code": code}, status=status.HTTP_200_OK)

        if User.objects.filter(email__iexact=email).exists():
            return Response(
                {
                    "detail": "Já existe uma conta com este email.",
                    "code": "email_already_exists",
                },
                status=status.HTTP_409_CONFLICT,
            )

        if get_active_invitation_for_email(email, ["company"]):
            return Response(
                {
                    "detail": "Já existe um convite ativo para este email.",
                    "code": "email_already_invited",
                },
                status=status.HTTP_409_CONFLICT,
            )

        if course_ids:
            courses = Course.objects.filter(id__in=course_ids)
            found_ids = set(courses.values_list("id", flat=True))
            if found_ids != set(course_ids):
                return Response({"detail": "Cursos inválidos."}, status=status.HTTP_400_BAD_REQUEST)
        else:
            courses = Course.objects.none()

        expires_at = timezone.now() + timedelta(hours=72)
        try:
            invitation = Invitation.objects.create(
                email=email,
                role="company",
                target_role="company",
                expires_at=expires_at,
                created_by=request.user if request.user and request.user.is_authenticated else None,
            )
            if course_ids:
                InvitationCourse.objects.filter(invitation=invitation).delete()
                InvitationCourse.objects.bulk_create(
                    [InvitationCourse(invitation=invitation, course=course) for course in courses]
                )
            send_invitation_email(invitation.email, invitation.token, invitation.target_role or invitation.role)
            extra = {
                "event": "invitation_created",
                "email": _mask_email(email),
                "role": invitation.target_role or invitation.role,
                "created_by": request.user.id if request.user and request.user.is_authenticated else None,
                "expires_at": expires_at.isoformat() if expires_at else None,
                "invitation_id": invitation.id,
            }
            logger.info("invitation_created", extra=maybe_add_token_prefix(extra, invitation.token))
        except Exception:
            logger.exception(
                "invitation_create_failed",
                extra={
                    "event": "invitation_create_failed",
                    "email": _mask_email(email),
                    "created_by": request.user.id if request.user and request.user.is_authenticated else None,
                },
            )
            if settings.DEBUG:
                raise
            return Response(
                {"detail": "Erro ao criar convite."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            {"detail": "Convite criado.", "token": str(invitation.token), "expires_at": expires_at},
            status=status.HTTP_201_CREATED,
        )


class CompanyInviteSignupView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        token = request.data.get("invitation_token")
        nif = request.data.get("nif")
        company_name = request.data.get("company_name", "")
        profile_payload = {
            "legal_name": request.data.get("legal_name"),
            "trade_name": request.data.get("trade_name"),
            "company_email": request.data.get("company_email"),
            "phone": request.data.get("phone"),
            "mobile": request.data.get("mobile"),
            "website": request.data.get("website"),
            "address_line": request.data.get("address_line"),
            "postal_code": request.data.get("postal_code"),
            "city": request.data.get("city"),
            "contact_name": request.data.get("contact_name"),
            "contact_role": request.data.get("contact_role"),
            "contact_email": request.data.get("contact_email"),
            "contact_mobile": request.data.get("contact_mobile"),
            "description": request.data.get("description"),
        }
        data_origin = sanitize_company_data_origin(request.data.get("data_origin"))
        lookup_meta = build_company_lookup_meta(request.data.get("lookup_meta"))
        requested_areas = (request.data.get("requested_areas") or "").strip()
        requested_course_ids_raw = request.data.get("requested_course_ids")
        password1 = request.data.get("password1") or request.data.get("password")
        password2 = request.data.get("password2") or password1

        if not token or not nif or not password1:
            return Response({"detail": "Token, NIF e password são obrigatórios."}, status=400)
        if password1 != password2:
            return Response({"detail": "As passwords não coincidem."}, status=400)
        if not profile_payload.get("company_email"):
            profile_payload["company_email"] = request.data.get("email") or ""
        missing_fields = {}
        for field in ["legal_name", "company_email", "contact_name", "contact_email"]:
            if not profile_payload.get(field):
                missing_fields[field] = "Campo obrigatório."
        if missing_fields:
            return Response(missing_fields, status=status.HTTP_400_BAD_REQUEST)
        try:
            requested_course_ids = validate_requested_course_ids(
                normalize_requested_course_ids(requested_course_ids_raw)
            )
        except ValueError:
            return Response(
                {"requested_course_ids": "Selecione apenas cursos válidos."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        token_hash = Invitation.hash_token(token)
        invitation = Invitation.objects.filter(token_hash=token_hash).first()
        if not invitation:
            return Response({"detail": "Convite inválido."}, status=status.HTTP_404_NOT_FOUND)
        if invitation.role != "company":
            return Response({"detail": "Convite inválido para empresa."}, status=status.HTTP_403_FORBIDDEN)

        now = timezone.now()
        if invitation.accepted:
            return Response({"detail": "Convite já utilizado."}, status=status.HTTP_410_GONE)
        if invitation.revoked_at or (invitation.expires_at and invitation.expires_at <= now):
            logger.info(
                "invitation_expired",
                extra=maybe_add_token_prefix(
                    {
                        "event": "invitation_expired",
                        "email": _mask_email(invitation.email),
                        "status": "used_or_expired",
                    },
                    invitation.token,
                ),
            )
            return Response({"detail": "Convite expirado."}, status=status.HTTP_410_GONE)

        email = invitation.email.lower().strip()
        if email_conflict(email):
            return _duplicate_email_response(email)

        user = get_unique_user_by_email(email)
        if user and user.role != "company":
            return Response({"detail": "Utilizador existente com outro perfil."}, status=status.HTTP_409_CONFLICT)

        if CompanyProfile.objects.filter(nif=nif).exists():
            return Response(
                {
                    "detail": "O NIF já existe associado a outra conta. Insira um NIF diferente ou contacte o Diretor de Curso."
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            with transaction.atomic():
                if not user:
                    base_username = email.split("@")[0]
                    counter = 1
                    username = base_username
                    while User.objects.filter(username=username).exists():
                        username = f"{base_username}{counter}"
                        counter += 1
                    user = User.objects.create_user(
                        username=username,
                        email=email,
                        role="company",
                        password=password1,
                    )
                else:
                    user.set_password(password1)
                    user.role = "company"
                    user.save(update_fields=["password", "role"])

                if CompanyProfile.objects.filter(nif=nif).exclude(user=user).exists():
                    raise IntegrityError("duplicate_nif")

                profile, _ = CompanyProfile.objects.get_or_create(
                    user=user,
                    defaults={
                        "nif": nif,
                        "nome_empresa": company_name,
                        "name": company_name,
                        "legal_name": company_name,
                        "email": email,
                        "company_email": email,
                        "status": CompanyProfile.STATUS_PENDING,
                    },
                )
                if not profile.nif:
                    profile.nif = nif
                if company_name:
                    profile.nome_empresa = company_name
                    if not profile.name:
                        profile.name = company_name
                    if not profile.legal_name:
                        profile.legal_name = company_name
                if not profile.email:
                    profile.email = email
                if not profile.company_email:
                    profile.company_email = email
                if profile_payload.get("legal_name"):
                    profile.legal_name = profile_payload["legal_name"]
                if profile_payload.get("trade_name"):
                    profile.trade_name = profile_payload["trade_name"]
                if profile_payload.get("company_email"):
                    profile.company_email = profile_payload["company_email"]
                    profile.email = profile_payload["company_email"]
                for field in [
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
                ]:
                    value = profile_payload.get(field)
                    if value is not None:
                        setattr(profile, field, value)
                profile.status = CompanyProfile.STATUS_PENDING
                profile.tipo_validacao = "automatic" if lookup_meta.get("provider") else "manual"
                profile.data_origin = data_origin
                profile.lookup_meta = lookup_meta
                invite_course_ids = list(
                    InvitationCourse.objects.filter(invitation=invitation).values_list("course_id", flat=True)
                )
                if not requested_course_ids and invite_course_ids:
                    requested_course_ids = invite_course_ids
                profile.requested_course_ids = requested_course_ids
                profile.requested_areas = requested_areas
                profile.save()
        except IntegrityError:
            return Response(
                {
                    "detail": "O NIF já existe associado a outra conta. Insira um NIF diferente ou contacte o Diretor de Curso."
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        invitation.accepted = True
        invitation.save(update_fields=["accepted"])

        dispatch_notification(COMPANY_INVITE_SIGNUP_PENDING, profile, actor=user)

        logger.info(
            "invitation_accepted",
            extra=maybe_add_token_prefix(
                {
                    "event": "invitation_accepted",
                    "email": _mask_email(invitation.email),
                    "user_id": user.id,
                    "role": user.role,
                },
                invitation.token,
            ),
        )
        logger.warning(
            "legacy_invitation_accepted",
            extra=maybe_add_token_prefix(
                {
                    "event": "legacy_invitation_accepted",
                    "invitation_id": invitation.id,
                    "email": _mask_email(invitation.email),
                    "role": invitation.target_role or invitation.role,
                },
                invitation.token,
            ),
        )

        return Response(
            {"detail": "Conta criada. Complete o onboarding após iniciar sessão."},
            status=status.HTTP_201_CREATED,
        )


class CompanyPasswordResetRequestView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [CompanyPasswordResetThrottle]

    def post(self, request):
        email = request.data.get("email", "").strip().lower()
        if not email:
            return Response({"detail": "Email é obrigatório."}, status=status.HTTP_400_BAD_REQUEST)

        if email_conflict(email):
            return Response(status=status.HTTP_200_OK)

        user = get_unique_user_by_email(email)
        if user and user.role in BUSINESS_AUTH_ROLES:
            raw_token, reset_token = send_company_password_reset(
                user=user,
                request_ip=_client_ip(request),
                source="company_password_reset",
                audit=False,
            )
            logger.info(
                "company_password_reset_requested",
                extra=maybe_add_token_prefix(
                    {
                        "event": "company_password_reset_requested",
                        "user_id": user.id,
                        "email": _mask_email(email),
                        "ip": _client_ip(request),
                        "expires_at": reset_token.expires_at.isoformat(),
                    },
                    raw_token,
                ),
            )
        else:
            logger.info(
                "company_password_reset_ignored",
                extra={
                    "event": "company_password_reset_ignored",
                    "reason": "USER_NOT_FOUND_OR_WRONG_ROLE",
                    "email": _mask_email(email),
                    "ip": _client_ip(request),
                },
            )

        return Response(
            {"detail": "Se o email existir, irá receber instruções para redefinir a password."},
            status=status.HTTP_200_OK,
        )


class CompanyPasswordResetConfirmView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [CompanyPasswordResetConfirmThrottle]

    def post(self, request):
        uid = request.data.get("uid")
        token = request.data.get("token")
        password1 = request.data.get("password1") or request.data.get("password")
        password2 = request.data.get("password2") or password1

        if not uid or not token or not password1:
            return Response(
                {"detail": "Token, UID e password são obrigatórios."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if password1 != password2:
            return Response({"detail": "As passwords não coincidem."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            user_id = force_str(urlsafe_base64_decode(uid))
        except Exception:
            logger.info(
                "company_password_reset_failed",
                extra={
                    "event": "company_password_reset_failed",
                    "reason": "UID_INVALID",
                    "ip": _client_ip(request),
                },
            )
            return Response({"detail": "Token inválido ou expirado."}, status=status.HTTP_400_BAD_REQUEST)

        user = User.objects.filter(id=user_id).first()
        if not user or user.role not in BUSINESS_AUTH_ROLES:
            logger.info(
                "company_password_reset_failed",
                extra={
                    "event": "company_password_reset_failed",
                    "reason": "USER_NOT_FOUND_OR_WRONG_ROLE",
                    "user_id": user_id,
                    "ip": _client_ip(request),
                },
            )
            return Response({"detail": "Token inválido ou expirado."}, status=status.HTTP_400_BAD_REQUEST)

        token_hash = PasswordResetToken.hash_token(token)
        reset_token = PasswordResetToken.objects.filter(user=user, token_hash=token_hash).first()
        if not reset_token:
            logger.info(
                "company_password_reset_failed",
                extra={
                    "event": "company_password_reset_failed",
                    "reason": "TOKEN_NOT_FOUND",
                    "user_id": user.id,
                    "ip": _client_ip(request),
                },
            )
            return Response({"detail": "Token inválido ou expirado."}, status=status.HTTP_400_BAD_REQUEST)

        reset_token.attempts_count += 1

        if reset_token.used_at:
            reset_token.save(update_fields=["attempts_count"])
            logger.info(
                "company_password_reset_failed",
                extra={
                    "event": "company_password_reset_failed",
                    "reason": "TOKEN_USED",
                    "user_id": user.id,
                    "ip": _client_ip(request),
                },
            )
            return Response({"detail": "Token inválido ou expirado."}, status=status.HTTP_400_BAD_REQUEST)

        if reset_token.is_expired():
            reset_token.save(update_fields=["attempts_count"])
            logger.info(
                "company_password_reset_failed",
                extra={
                    "event": "company_password_reset_failed",
                    "reason": "TOKEN_EXPIRED",
                    "user_id": user.id,
                    "ip": _client_ip(request),
                },
            )
            return Response({"detail": "Token inválido ou expirado."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            validate_password(password1, user=user)
        except ValidationError as exc:
            reset_token.save(update_fields=["attempts_count"])
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)

        now = timezone.now()
        with transaction.atomic():
            user.set_password(password1)
            user.save(update_fields=["password"])
            reset_token.used_at = now
            reset_token.save(update_fields=["used_at", "attempts_count"])
            PasswordResetToken.objects.filter(user=user, used_at__isnull=True).exclude(
                id=reset_token.id
            ).update(used_at=now)

        revoked = _blacklist_user_refresh_tokens(user)
        logger.info(
            "company_password_reset_success",
            extra={
                "event": "company_password_reset_success",
                "user_id": user.id,
                "ip": _client_ip(request),
                "refresh_tokens_revoked": revoked,
            },
        )
        return Response({"detail": "Password alterada com sucesso."}, status=status.HTTP_200_OK)
