# users/company_signup.py

from dj_rest_auth.registration.serializers import RegisterSerializer
from rest_framework import serializers, status
from rest_framework.exceptions import APIException
from rest_framework.views import APIView
from rest_framework.response import Response
from django.db import IntegrityError, OperationalError, ProgrammingError, transaction
from users.models import CompanyProfile, User
from users.services.company_data_lookup import (
    build_company_lookup_meta,
    sanitize_company_data_origin,
)
from users.services.company_preferences import (
    normalize_requested_course_ids,
    validate_requested_course_ids,
)
from users.services.email_identity import has_duplicate_email_users
from users.utils.notifications import COMPANY_REGISTERED_PENDING, dispatch_notification
import uuid

FORBIDDEN_DOMAINS = (
    "@alunos.univ.pt",
    "@docentes.univ.pt",
)

PREFERENCE_SCHEMA_FIELDS = ("requested_course_ids", "requested_areas")


class CompanyRegistrationSchemaOutdated(APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = (
        "O registo de empresas está temporariamente indisponível porque a base de dados "
        "ainda não foi atualizada. Execute as migrações pendentes e tente novamente."
    )
    default_code = "schema_outdated"


def _is_preferences_schema_error(exc: Exception) -> bool:
    message = str(exc).lower()
    return any(field in message for field in PREFERENCE_SCHEMA_FIELDS)

class CompanyRegisterSerializer(RegisterSerializer):
    username = serializers.CharField(required=False, allow_blank=True)
    nif = serializers.CharField(write_only=True, required=True)
    legal_name = serializers.CharField(required=False, allow_blank=True)
    trade_name = serializers.CharField(required=False, allow_blank=True)
    company_email = serializers.EmailField(required=False, allow_blank=True)
    phone = serializers.CharField(required=False, allow_blank=True)
    mobile = serializers.CharField(required=False, allow_blank=True)
    website = serializers.URLField(required=False, allow_blank=True)
    address_line = serializers.CharField(required=False, allow_blank=True)
    postal_code = serializers.CharField(required=False, allow_blank=True)
    city = serializers.CharField(required=False, allow_blank=True)
    contact_name = serializers.CharField(required=False, allow_blank=True)
    contact_role = serializers.CharField(required=False, allow_blank=True)
    contact_email = serializers.EmailField(required=False, allow_blank=True)
    contact_mobile = serializers.CharField(required=False, allow_blank=True)
    description = serializers.CharField(required=False, allow_blank=True)
    data_origin = serializers.JSONField(required=False)
    lookup_meta = serializers.JSONField(required=False)
    requested_course_ids = serializers.ListField(child=serializers.IntegerField(), required=False, allow_empty=True)
    requested_areas = serializers.CharField(required=False, allow_blank=True)

    def validate_email(self, value):
        email = value.lower()
        if email.endswith(FORBIDDEN_DOMAINS):
            raise serializers.ValidationError(
                "Utilize o botão 'Entrar com Google' para contas da escola."
            )
        if User.objects.filter(email__iexact=email).exists() or has_duplicate_email_users(email):
            raise serializers.ValidationError(
                "Já existe uma conta com este email. Utilize o login ou contacte a escola."
            )
        return email

    def validate_nif(self, value):
        if not value.isdigit() or len(value) != 9:
            raise serializers.ValidationError("O NIF deve conter exatamente 9 dígitos.")
        if CompanyProfile.objects.filter(nif=value).exists():
            raise serializers.ValidationError(
                "O NIF já existe associado a outra conta. Insira um NIF diferente ou contacte o Diretor de Curso."
            )
        return value

    def validate(self, attrs):
        if "role" in self.initial_data:
            raise serializers.ValidationError(
                {
                    "role": "Não envie 'role'; será definido automaticamente como 'company'."
                }
            )
        if not attrs.get("company_email") and attrs.get("email"):
            attrs["company_email"] = attrs.get("email")
        required_fields = ["legal_name", "contact_name", "contact_email"]
        missing = {}
        for field in required_fields:
            if not attrs.get(field):
                missing[field] = "Campo obrigatório."
        if missing:
            raise serializers.ValidationError(missing)
        attrs["data_origin"] = sanitize_company_data_origin(attrs.get("data_origin"))
        attrs["lookup_meta"] = build_company_lookup_meta(attrs.get("lookup_meta"))
        try:
            attrs["requested_course_ids"] = validate_requested_course_ids(
                normalize_requested_course_ids(attrs.get("requested_course_ids"))
            )
        except ValueError:
            raise serializers.ValidationError(
                {"requested_course_ids": "Selecione apenas cursos válidos."}
            )
        attrs["requested_areas"] = (attrs.get("requested_areas") or "").strip()
        return super().validate(attrs)

    def save(self, request):
        if not self.validated_data.get("username"):
            email = self.validated_data.get("email", "")
            base = email.split("@")[0] if email else ""
            if not base:
                base = uuid.uuid4().hex[:20]
            username = base
            counter = 1
            while User.objects.filter(username=username).exists():
                username = f"{base}{counter}"
                counter += 1
                if len(username) > User._meta.get_field("username").max_length:
                    base = uuid.uuid4().hex[:20]
                    username = base
                    counter = 1
            self.validated_data["username"] = username

        try:
            with transaction.atomic():
                user = super().save(request)
                user.role = "company"
                user.save(update_fields=["role"])

                nif = self.validated_data.get("nif")
                data_origin = self.validated_data.get("data_origin") or {}
                lookup_meta = self.validated_data.get("lookup_meta") or {}
                requested_course_ids = self.validated_data.get("requested_course_ids") or []
                requested_areas = (self.validated_data.get("requested_areas") or "").strip()

                # Sempre cria com estado pending; validação posterior via endpoint de validação.
                legal_name = self.validated_data.get("legal_name") or ""
                trade_name = self.validated_data.get("trade_name") or ""
                company_email = self.validated_data.get("company_email") or user.email
                profile = CompanyProfile.objects.create(
                    user=user,
                    nif=nif,
                    nome_empresa=legal_name or trade_name,
                    name=legal_name,
                    legal_name=legal_name,
                    trade_name=trade_name,
                    email=company_email,
                    company_email=company_email,
                    phone=self.validated_data.get("phone", ""),
                    mobile=self.validated_data.get("mobile", ""),
                    website=self.validated_data.get("website", ""),
                    address_line=self.validated_data.get("address_line", ""),
                    postal_code=self.validated_data.get("postal_code", ""),
                    city=self.validated_data.get("city", ""),
                    contact_name=self.validated_data.get("contact_name", ""),
                    contact_role=self.validated_data.get("contact_role", ""),
                    contact_email=self.validated_data.get("contact_email", ""),
                    contact_mobile=self.validated_data.get("contact_mobile", ""),
                    description=self.validated_data.get("description", ""),
                    status=CompanyProfile.STATUS_PENDING,
                    tipo_validacao="automatic" if lookup_meta.get("provider") else "manual",
                    data_origin=data_origin,
                    lookup_meta=lookup_meta,
                    requested_course_ids=requested_course_ids,
                    requested_areas=requested_areas,
                )
                dispatch_notification(COMPANY_REGISTERED_PENDING, profile, actor=user)
        except IntegrityError:
            raise serializers.ValidationError(
                {
                    "nif": "O NIF já existe associado a outra conta. Insira um NIF diferente ou contacte o Diretor de Curso."
                }
            )
        except (ProgrammingError, OperationalError) as exc:
            if _is_preferences_schema_error(exc):
                raise CompanyRegistrationSchemaOutdated() from exc
            raise

        return user
    
class CompanyRegisterView(APIView):
    permission_classes = []
    authentication_classes = []
    serializer_class = CompanyRegisterSerializer

    def post(self, request, *args, **kwargs):
        serializer = self.serializer_class(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        serializer.save(request)
        return Response(
            {"message": "Conta criada. Complete o onboarding após iniciar sessão."},
            status=status.HTTP_201_CREATED,
        )
