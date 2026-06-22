"""Phase 2 — company-side management of locations, tutors and settings.

Scope of this module:
- list/create/edit/deactivate ``CompanyLocation``;
- list/create/edit/deactivate ``CompanyTutor`` (provisional direct-create
  flow — the full invite pipeline lands in a later phase);
- read/write the ``CompanyProfile.uses_tutors`` opt-in flag.

All endpoints are strictly scoped to the **institutional** account
(``User.role == "company"``). Tutor accounts are rejected by the
``IsCompanyInstitutionalUser`` permission before reaching any view, and
each queryset is filtered by ``request.user.company_profile`` so a
company can never see or touch another company's data.

Nothing in this module changes operational responsibilities on existing
internship assignments. ``InternshipAssignment.company_tutor`` and
``company_location`` are still populated only by the legacy/direct paths
introduced in Phase 1; Phase 3 will wire assignment-side attribution.
"""

from __future__ import annotations

import secrets
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.utils import timezone
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core import audit as domain_audit
from core import policies as policy
from core.policies import roles as policy_roles
from internships.models import InternshipAssignment
from internships.services.assignment_notifications import sync_assignment_notifications
from internships.services.operational_responsibility import fallback_assignment_to_company
from users.models import CompanyLocation, CompanyProfile, CompanyTutor, Invite
from users.permissions import (
    IsApprovedCompany,
    IsCompanyInstitutionalUser,
    IsDirectorOrSuperDirector,
)
from users.services.acting_context import (
    DIRECTOR_CONTEXT,
    SUPER_DIRECTOR_CONTEXT,
    get_request_acting_context,
)
from users.services.company_course_scopes import (
    filter_companies_by_course_scope,
    filter_companies_for_director_visibility,
)
from users.services.notifications import create_notifications
from users.utils.send_invitation_email import send_invitation_email
from users.utils.school_years import get_active_school_year

User = get_user_model()


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

# Statuses that should be considered "still in flight" for the purposes of
# blocking deactivation. They include both proposed (not yet decided by the
# student) and accepted, which is the only active runtime state today.
_ACTIVE_ASSIGNMENT_STATUSES = (
    InternshipAssignment.STATUS_PROPOSED,
    InternshipAssignment.STATUS_ACCEPTED,
    InternshipAssignment.STATUS_INTERRUPTION_REQUESTED,
)


def _get_company_profile_or_403(request) -> CompanyProfile:
    profile = getattr(request.user, "company_profile", None)
    if profile is None:
        raise PermissionDenied("Perfil de empresa não encontrado.")
    return profile


# ---------------------------------------------------------------------------
# CompanyLocation
# ---------------------------------------------------------------------------


class CompanyLocationSerializer(serializers.ModelSerializer):
    tutors_count = serializers.IntegerField(read_only=True)
    assignments_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = CompanyLocation
        fields = [
            "id",
            "name",
            "address_line",
            "postal_code",
            "city",
            "phone",
            "email",
            "notes",
            "is_active",
            "tutors_count",
            "assignments_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "tutors_count",
            "assignments_count",
            "created_at",
            "updated_at",
        ]

    def to_internal_value(self, data):
        if "address" in data and "address_line" not in data:
            data = data.copy()
            data["address_line"] = data.get("address")
        return super().to_internal_value(data)

    def _clean_text(self, value):
        return (value or "").strip()

    def validate_name(self, value):
        value = self._clean_text(value)
        if not value:
            raise serializers.ValidationError("O nome da unidade é obrigatório.")
        return value

    def validate_address_line(self, value):
        return self._clean_text(value)

    def validate_postal_code(self, value):
        return self._clean_text(value)

    def validate_city(self, value):
        return self._clean_text(value)

    def validate_phone(self, value):
        return self._clean_text(value)

    def validate_email(self, value):
        return self._clean_text(value)

    def validate_notes(self, value):
        return self._clean_text(value)

    def validate(self, attrs):
        company = self.context.get("company")
        name = attrs.get("name")
        if company and name:
            qs = CompanyLocation.objects.filter(company=company, name__iexact=name)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(
                    {"name": "Já existe uma unidade com este nome para a empresa."}
                )
        return attrs


class CompanyLocationViewSet(viewsets.ModelViewSet):
    serializer_class = CompanyLocationSerializer
    permission_classes = [IsAuthenticated, IsCompanyInstitutionalUser, IsApprovedCompany]

    def get_serializer_context(self):
        context = super().get_serializer_context()
        try:
            context["company"] = _get_company_profile_or_403(self.request)
        except PermissionDenied:
            pass
        return context

    def get_queryset(self):
        profile = _get_company_profile_or_403(self.request)
        return (
            CompanyLocation.objects.filter(company=profile)
            .annotate(
                tutors_count=Count(
                    "default_for_tutors",
                    filter=Q(default_for_tutors__is_active=True),
                    distinct=True,
                ),
                assignments_count=Count("internship_assignments", distinct=True),
            )
            .order_by("name")
        )

    def perform_create(self, serializer):
        profile = _get_company_profile_or_403(self.request)
        location = serializer.save(company=profile)
        domain_audit.log(
            "company_location_created",
            actor=self.request.user,
            entity=profile,
            metadata={"location_id": location.id},
        )

    def perform_update(self, serializer):
        profile = _get_company_profile_or_403(self.request)
        location = serializer.save()
        domain_audit.log(
            "company_location_updated",
            actor=self.request.user,
            entity=profile,
            metadata={"location_id": location.id},
        )

    def destroy(self, request, *args, **kwargs):
        location = self.get_object()
        tutors_total = location.default_for_tutors.count()
        assignments_total = location.internship_assignments.count()
        if tutors_total or assignments_total:
            raise ValidationError(
                {
                    "detail": (
                        "Não é possível remover esta unidade porque tem tutores ou "
                        "estágios associados. Desative a unidade em vez de a apagar."
                    ),
                    "tutors_count": tutors_total,
                    "assignments_count": assignments_total,
                }
            )
        return super().destroy(request, *args, **kwargs)

    @action(detail=True, methods=["post"], url_path="deactivate")
    def deactivate(self, request, pk=None):
        location = self.get_object()
        active_tutors = location.default_for_tutors.filter(is_active=True).count()
        if active_tutors:
            raise ValidationError(
                {
                    "detail": (
                        "Não é possível desativar a unidade enquanto existirem tutores "
                        "ativos com esta unidade como predefinição."
                    ),
                    "active_tutors_count": active_tutors,
                }
            )
        if not location.is_active:
            return Response(self.get_serializer(location).data)
        location.is_active = False
        location.save(update_fields=["is_active", "updated_at"])
        return Response(self.get_serializer(location).data)

    @action(detail=True, methods=["post"], url_path="activate")
    def activate(self, request, pk=None):
        location = self.get_object()
        if location.is_active:
            return Response(self.get_serializer(location).data)
        location.is_active = True
        location.save(update_fields=["is_active", "updated_at"])
        return Response(self.get_serializer(location).data)


# ---------------------------------------------------------------------------
# CompanyTutor
# ---------------------------------------------------------------------------


def _annotate_tutor_counts(queryset):
    """Annotate per-tutor assignment counts.

    ``assigned_assignments_count`` counts every assignment ever attributed
    to the tutor; ``active_assignments_count`` counts only those still in
    flight (see ``_ACTIVE_ASSIGNMENT_STATUSES``).
    """
    return queryset.annotate(
        assigned_assignments_count=Count(
            "user__internship_assignments_as_tutor",
            distinct=True,
        ),
        active_assignments_count=Count(
            "user__internship_assignments_as_tutor",
            filter=Q(
                user__internship_assignments_as_tutor__status__in=_ACTIVE_ASSIGNMENT_STATUSES
            ),
            distinct=True,
        ),
    )


def _tutor_has_active_assignments(tutor: CompanyTutor) -> int:
    return InternshipAssignment.objects.filter(
        company_tutor=tutor.user,
        status__in=_ACTIVE_ASSIGNMENT_STATUSES,
    ).count()


class CompanyTutorReadSerializer(serializers.ModelSerializer):
    user_id = serializers.IntegerField(source="user.id", read_only=True)
    name = serializers.SerializerMethodField()
    email = serializers.EmailField(source="user.email", read_only=True)
    default_location = serializers.PrimaryKeyRelatedField(read_only=True)
    default_location_name = serializers.CharField(
        source="default_location.name", read_only=True, default=""
    )
    assigned_assignments_count = serializers.IntegerField(read_only=True)
    active_assignments_count = serializers.IntegerField(read_only=True)
    invited_by_role = serializers.SerializerMethodField()
    invited_by_name = serializers.SerializerMethodField()

    class Meta:
        model = CompanyTutor
        fields = [
            "id",
            "user_id",
            "name",
            "email",
            "phone",
            "position",
            "default_location",
            "default_location_name",
            "is_active",
            "assigned_assignments_count",
            "active_assignments_count",
            "invited_by_role",
            "invited_by_name",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_name(self, obj):
        user = obj.user
        full = (user.get_full_name() or "").strip()
        return full or (user.email or "")

    def get_invited_by_role(self, obj):
        inviter = getattr(obj, "invited_by", None)
        return getattr(inviter, "role", "") or ""

    def get_invited_by_name(self, obj):
        inviter = getattr(obj, "invited_by", None)
        if not inviter:
            return ""
        return (inviter.get_full_name() or "").strip() or inviter.email or ""


class CompanyTutorCreateSerializer(serializers.Serializer):
    """Phase 2 direct-create flow.

    DEPRECATED in Phase 6 in favour of the formal invite pipeline
    (``CompanyTutorInviteViewSet`` + ``CompanyTutorInviteAcceptView``).
    Kept functional for migration/seed paths and as a fallback when the
    invite delivery fails, but the UI in production should call the
    invite endpoints. The accept flow exclusively goes through
    ``/api/tutor-invites/accept/``.
    """

    email = serializers.EmailField()
    first_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    phone = serializers.CharField(max_length=50, required=False, allow_blank=True)
    position = serializers.CharField(max_length=120, required=False, allow_blank=True)
    default_location = serializers.PrimaryKeyRelatedField(
        queryset=CompanyLocation.objects.all(),
        required=False,
        allow_null=True,
    )

    def validate_email(self, value):
        normalized = (value or "").strip().lower()
        if not normalized:
            raise serializers.ValidationError("Email obrigatório.")
        if User.objects.filter(email__iexact=normalized).exists():
            raise serializers.ValidationError(
                "Já existe um utilizador com este email. Para reassociar, contacte o suporte."
            )
        return normalized

    def validate(self, attrs):
        company = self.context.get("company")
        if company is None:
            raise serializers.ValidationError("Empresa não disponível no contexto.")
        location = attrs.get("default_location")
        if location is not None and location.company_id != company.id:
            raise serializers.ValidationError(
                {"default_location": "A unidade selecionada não pertence à empresa."}
            )
        return attrs

    def create(self, validated_data):
        company = self.context["company"]
        actor = self.context.get("actor")
        email = validated_data["email"]
        username = self._derive_username(email)
        with transaction.atomic():
            user = User.objects.create(
                username=username,
                email=email,
                first_name=validated_data.get("first_name", "") or "",
                last_name=validated_data.get("last_name", "") or "",
                role="company_tutor",
            )
            user.set_unusable_password()
            user.save(update_fields=["password"])
            tutor = CompanyTutor(
                user=user,
                company=company,
                default_location=validated_data.get("default_location"),
                phone=validated_data.get("phone", "") or "",
                position=validated_data.get("position", "") or "",
                invited_by=actor,
            )
            tutor.save()
        return tutor

    @staticmethod
    def _derive_username(email: str) -> str:
        base = (email or "").split("@", 1)[0] or "tutor"
        candidate = base
        suffix = 1
        while User.objects.filter(username=candidate).exists():
            suffix += 1
            candidate = f"{base}{suffix}"
        return candidate


class CompanyTutorUpdateSerializer(serializers.ModelSerializer):
    first_name = serializers.CharField(
        source="user.first_name", max_length=150, required=False, allow_blank=True
    )
    last_name = serializers.CharField(
        source="user.last_name", max_length=150, required=False, allow_blank=True
    )

    class Meta:
        model = CompanyTutor
        fields = [
            "first_name",
            "last_name",
            "phone",
            "position",
            "default_location",
        ]

    def validate_default_location(self, value):
        if value is None:
            return value
        company = self.instance.company
        if value.company_id != company.id:
            raise serializers.ValidationError(
                "A unidade selecionada não pertence à empresa."
            )
        return value

    def update(self, instance, validated_data):
        user_data = validated_data.pop("user", None) or {}
        with transaction.atomic():
            if user_data:
                user = instance.user
                changed = False
                if "first_name" in user_data:
                    user.first_name = user_data["first_name"] or ""
                    changed = True
                if "last_name" in user_data:
                    user.last_name = user_data["last_name"] or ""
                    changed = True
                if changed:
                    user.save(update_fields=["first_name", "last_name"])
            for attr, value in validated_data.items():
                setattr(instance, attr, value)
            instance.save()
        return instance


class CompanyTutorViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [IsAuthenticated, IsCompanyInstitutionalUser, IsApprovedCompany]

    def get_queryset(self):
        profile = _get_company_profile_or_403(self.request)
        qs = CompanyTutor.objects.select_related("user", "default_location").filter(
            company=profile
        )
        return _annotate_tutor_counts(qs).order_by(
            "-is_active", "user__last_name", "user__first_name", "user__email"
        )

    def get_serializer_class(self):
        if self.action == "create":
            return CompanyTutorCreateSerializer
        if self.action in {"update", "partial_update"}:
            return CompanyTutorUpdateSerializer
        return CompanyTutorReadSerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        try:
            context["company"] = _get_company_profile_or_403(self.request)
        except PermissionDenied:
            pass
        context["actor"] = getattr(self.request, "user", None)
        return context

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        tutor = serializer.save()
        # Re-fetch with annotations so the response carries the counts.
        annotated = self.get_queryset().get(pk=tutor.pk)
        read = CompanyTutorReadSerializer(annotated, context=self.get_serializer_context())
        return Response(read.data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        tutor = serializer.save()
        annotated = self.get_queryset().get(pk=tutor.pk)
        read = CompanyTutorReadSerializer(annotated, context=self.get_serializer_context())
        return Response(read.data)

    def destroy(self, request, *args, **kwargs):
        tutor = self.get_object()
        active_assignments = InternshipAssignment.objects.select_related("internship", "internship__company").filter(
            company_tutor=tutor.user,
            status__in=_ACTIVE_ASSIGNMENT_STATUSES,
        )
        fallback_count = active_assignments.count()
        for assignment in active_assignments:
            fallback_assignment_to_company(
                assignment,
                actor=request.user,
                reason="Tutor removido.",
                state=InternshipAssignment.OPERATIONAL_NEEDS_REASSIGNMENT,
            )
            sync_assignment_notifications(assignment)
        with transaction.atomic():
            company = tutor.company
            tutor_id = tutor.id
            user = tutor.user
            tutor.delete()
            user.delete()
            domain_audit.log(
                "company_tutor_removed",
                actor=request.user,
                entity=company,
                metadata={"tutor_id": tutor_id, "fallback_assignments": fallback_count},
            )
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["post"], url_path="deactivate")
    def deactivate(self, request, pk=None):
        tutor = self.get_object()
        active_assignments = InternshipAssignment.objects.select_related("internship", "internship__company").filter(
            company_tutor=tutor.user,
            status__in=_ACTIVE_ASSIGNMENT_STATUSES,
        )
        fallback_count = active_assignments.count()
        for assignment in active_assignments:
            fallback_assignment_to_company(
                assignment,
                actor=request.user,
                reason="Tutor desativado.",
                state=InternshipAssignment.OPERATIONAL_NEEDS_REASSIGNMENT,
            )
            sync_assignment_notifications(assignment)
        if not tutor.is_active:
            annotated = self.get_queryset().get(pk=tutor.pk)
            return Response(CompanyTutorReadSerializer(annotated).data)
        tutor.is_active = False
        tutor.save(update_fields=["is_active", "updated_at"])
        domain_audit.log(
            "company_tutor_deactivated",
            actor=request.user,
            entity=tutor.company,
            metadata={"tutor_id": tutor.id, "fallback_assignments": fallback_count},
        )
        annotated = self.get_queryset().get(pk=tutor.pk)
        return Response(CompanyTutorReadSerializer(annotated).data)

    @action(detail=True, methods=["post"], url_path="activate")
    def activate(self, request, pk=None):
        tutor = self.get_object()
        if tutor.is_active:
            annotated = self.get_queryset().get(pk=tutor.pk)
            return Response(CompanyTutorReadSerializer(annotated).data)
        tutor.is_active = True
        tutor.save(update_fields=["is_active", "updated_at"])
        annotated = self.get_queryset().get(pk=tutor.pk)
        return Response(CompanyTutorReadSerializer(annotated).data)


# ---------------------------------------------------------------------------
# CompanyProfile.uses_tutors — settings endpoint
# ---------------------------------------------------------------------------


class CompanySettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = CompanyProfile
        fields = ["uses_tutors"]


class CompanySettingsViewSet(
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """Singleton-style endpoint exposed at ``/api/company/settings/``.

    The only resource is the caller's own ``CompanyProfile``. ``GET`` is
    allowed only on the implicit ``current`` lookup so the URL stays free
    of identifiers; PATCH is the supported write verb.
    """

    serializer_class = CompanySettingsSerializer
    permission_classes = [IsAuthenticated, IsCompanyInstitutionalUser, IsApprovedCompany]
    lookup_field = "uuid"
    lookup_url_kwarg = "lookup"

    def get_queryset(self):
        profile = _get_company_profile_or_403(self.request)
        return CompanyProfile.objects.filter(pk=profile.pk)

    def get_object(self):
        return _get_company_profile_or_403(self.request)

    @action(detail=False, methods=["get", "patch"], url_path="current")
    def current(self, request):
        profile = self.get_object()
        if request.method.lower() == "get":
            return Response(self.get_serializer(profile).data)
        serializer = self.get_serializer(profile, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        new_value = serializer.validated_data.get("uses_tutors")
        if new_value is False and profile.uses_tutors is True:
            blocking = InternshipAssignment.objects.filter(
                internship__company=profile,
                company_tutor__isnull=False,
                status__in=_ACTIVE_ASSIGNMENT_STATUSES,
            ).count()
            if blocking:
                raise ValidationError(
                    {
                        "detail": (
                            "Não é possível desativar o modo tutor enquanto existirem "
                            "tutores atribuídos a estágios ativos."
                        ),
                        "active_assignments_with_tutor": blocking,
                    }
                )
        previous = profile.uses_tutors
        serializer.save()
        if previous != serializer.instance.uses_tutors:
            domain_audit.log(
                "company_tutors_enabled" if serializer.instance.uses_tutors else "company_tutors_disabled",
                actor=request.user,
                entity=profile,
                metadata={"source": "company_settings"},
            )
        return Response(self.get_serializer(profile).data)


# ---------------------------------------------------------------------------
# Phase 6 — real V2 invite flow for company_tutor
# ---------------------------------------------------------------------------


_TUTOR_INVITE_TTL = timedelta(days=7)


def _expire_stale_tutor_invites():
    """Soft-expire pending invites whose deadline passed.

    The DB partial-unique constraint on ``Invite`` only counts ``status="pending"``
    rows. Expiring stale rows lets a fresh invite for the same email
    succeed without explicit revoke.
    """
    Invite.objects.filter(
        target_role="company_tutor",
        status=Invite.STATUS_PENDING,
        expires_at__lte=timezone.now(),
    ).update(status=Invite.STATUS_EXPIRED)


class CompanyTutorInviteSerializer(serializers.Serializer):
    """Read shape for the company-side invite list."""

    id = serializers.UUIDField(read_only=True)
    email = serializers.EmailField(read_only=True)
    first_name = serializers.SerializerMethodField()
    last_name = serializers.SerializerMethodField()
    phone = serializers.SerializerMethodField()
    position = serializers.SerializerMethodField()
    default_location = serializers.SerializerMethodField()
    default_location_name = serializers.SerializerMethodField()
    status = serializers.CharField(read_only=True)
    target_role = serializers.CharField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)
    sent_at = serializers.DateTimeField(read_only=True)
    accepted_at = serializers.DateTimeField(read_only=True)
    expires_at = serializers.DateTimeField(read_only=True)
    resend_count = serializers.IntegerField(read_only=True)
    invited_by_role = serializers.SerializerMethodField()
    invited_by_name = serializers.SerializerMethodField()
    company_id = serializers.SerializerMethodField()
    company_name = serializers.SerializerMethodField()
    meta = serializers.JSONField(read_only=True)

    def _meta(self, obj):
        return obj.meta or {}

    def get_first_name(self, obj):
        return self._meta(obj).get("first_name") or ""

    def get_last_name(self, obj):
        return self._meta(obj).get("last_name") or ""

    def get_phone(self, obj):
        return self._meta(obj).get("phone") or ""

    def get_position(self, obj):
        return self._meta(obj).get("position") or ""

    def get_default_location(self, obj):
        return self._meta(obj).get("default_location_id")

    def get_default_location_name(self, obj):
        meta = self._meta(obj)
        location_id = meta.get("default_location_id")
        if not location_id:
            return ""
        name = meta.get("default_location_name")
        if name:
            return name
        return (
            CompanyLocation.objects.filter(pk=location_id)
            .values_list("name", flat=True)
            .first()
            or ""
        )

    def get_invited_by_role(self, obj):
        return self._meta(obj).get("invited_by_role") or "company"

    def get_invited_by_name(self, obj):
        meta = self._meta(obj)
        name = (meta.get("invited_by_name") or "").strip()
        if name:
            return name
        creator = getattr(obj, "created_by", None)
        if creator is None:
            return ""
        return (getattr(creator, "get_full_name", lambda: "")() or creator.email or "")

    def get_company_id(self, obj):
        return self._meta(obj).get("company_id")

    def get_company_name(self, obj):
        return self._meta(obj).get("company_name") or ""


class CompanyTutorInviteCreateSerializer(serializers.Serializer):
    email = serializers.EmailField()
    first_name = serializers.CharField(max_length=150, required=True)
    last_name = serializers.CharField(max_length=150, required=True)
    phone = serializers.CharField(max_length=50, required=True)
    position = serializers.CharField(max_length=120, required=True)
    default_location = serializers.PrimaryKeyRelatedField(
        queryset=CompanyLocation.objects.all(),
        required=False,
        allow_null=True,
    )

    def validate_email(self, value):
        normalized = (value or "").strip().lower()
        if not normalized:
            raise serializers.ValidationError("Email obrigatório.")
        if User.objects.filter(email__iexact=normalized).exists():
            raise serializers.ValidationError(
                "Já existe um utilizador com este email."
            )
        return normalized

    def validate(self, attrs):
        company = self.context.get("company")
        if company is None:
            raise serializers.ValidationError("Empresa não disponível no contexto.")
        required = {
            "first_name": "Primeiro nome obrigatório.",
            "last_name": "Apelido obrigatório.",
            "phone": "Telefone obrigatório.",
            "position": "Cargo/função obrigatório.",
        }
        errors = {
            field: message
            for field, message in required.items()
            if not str(attrs.get(field) or "").strip()
        }
        location = attrs.get("default_location")
        if (
            location is None
            and CompanyLocation.objects.filter(company=company, is_active=True).exists()
        ):
            errors["default_location"] = "Unidade obrigatória quando a empresa tem unidades ativas."
        if errors:
            raise serializers.ValidationError(errors)
        if location is not None and location.company_id != company.id:
            raise serializers.ValidationError(
                {"default_location": "A unidade selecionada não pertence à empresa."}
            )
        # Block duplicate pending invites for the same email + company.
        _expire_stale_tutor_invites()
        if Invite.objects.filter(
            target_role="company_tutor",
            email__iexact=attrs["email"],
            status=Invite.STATUS_PENDING,
            meta__company_id=company.id,
        ).exists():
            raise serializers.ValidationError(
                {"email": "Já existe um convite pendente para este email."}
            )
        return attrs


class CompanyTutorInviteAcceptSerializer(serializers.Serializer):
    token = serializers.CharField(write_only=True)
    password = serializers.CharField(write_only=True, min_length=8)
    password_confirm = serializers.CharField(write_only=True, required=False, allow_blank=True)
    confirm_password = serializers.CharField(write_only=True, required=False, allow_blank=True)
    first_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True)

    def validate(self, attrs):
        confirmation = attrs.get("password_confirm") or attrs.get("confirm_password") or ""
        if confirmation and confirmation != attrs.get("password"):
            raise serializers.ValidationError({"password_confirm": "As passwords não coincidem."})
        return attrs


# ---------------------------------------------------------------------------
# Shared invite helpers (used by company + director origins)
# ---------------------------------------------------------------------------


def _build_invite_meta(
    *,
    company: CompanyProfile,
    invited_by_role: str,
    invited_by_user,
    location: CompanyLocation | None,
    first_name: str,
    last_name: str,
    phone: str,
    position: str,
) -> dict:
    actor_name = ""
    if invited_by_user is not None:
        actor_name = (
            (getattr(invited_by_user, "get_full_name", lambda: "")() or "").strip()
            or (invited_by_user.email or "")
        )
    return {
        "company_id": company.id,
        "company_name": company.legal_name or company.trade_name or company.company_email or "",
        "default_location_id": location.id if location else None,
        "default_location_name": location.name if location else "",
        "phone": phone or "",
        "position": position or "",
        "first_name": first_name or "",
        "last_name": last_name or "",
        "invited_by_role": invited_by_role,
        "invited_by_user_id": getattr(invited_by_user, "id", None),
        "invited_by_name": actor_name,
    }


def _notify_company_tutor_event(
    *,
    company: CompanyProfile,
    notification_type: str,
    title: str,
    message: str,
    link: str,
    actor=None,
):
    recipient = getattr(company, "user", None)
    if not recipient:
        return
    create_notifications(
        recipients=[recipient],
        notification_type=notification_type,
        title=title,
        message=message,
        link=link,
        actor=actor,
        send_email=False,
    )


def _create_tutor_invite(
    *,
    company: CompanyProfile,
    actor,
    invited_by_role: str,
    email: str,
    first_name: str,
    last_name: str,
    phone: str,
    position: str,
    default_location: CompanyLocation | None,
):
    """Create a pending tutor invite + send email.

    Used by both the institutional company flow and the new director flow.
    Centralizing this here keeps token issuance + meta shape consistent.
    """

    meta = _build_invite_meta(
        company=company,
        invited_by_role=invited_by_role,
        invited_by_user=actor,
        location=default_location,
        first_name=first_name,
        last_name=last_name,
        phone=phone,
        position=position,
    )
    raw_token = secrets.token_urlsafe(32)
    token_hash = Invite.hash_token(raw_token)
    with transaction.atomic():
        try:
            invite = Invite.objects.create(
                email=email,
                role="company_tutor",
                target_role="company_tutor",
                status=Invite.STATUS_PENDING,
                token_hash=token_hash,
                expires_at=timezone.now() + _TUTOR_INVITE_TTL,
                created_by=actor,
                meta=meta,
            )
        except IntegrityError:
            raise ValidationError(
                {"email": "Já existe um convite pendente para este email."}
            )
    send_invitation_email(
        invite.email,
        raw_token,
        "company_tutor",
        company_name=meta["company_name"],
        location_name=meta["default_location_name"],
        position=meta["position"],
    )
    invite.sent_at = timezone.now()
    invite.save(update_fields=["sent_at"])
    if invited_by_role == "company":
        _audit_event = "company_tutor_invite_created_by_company"
    else:
        _audit_event = "company_tutor_invite_created_by_director"
    domain_audit.log(
        _audit_event,
        actor=actor,
        entity=company,
        metadata={
            "invite_id": str(invite.id),
            "email": email,
            "company_id": company.id,
            "invited_by_role": invited_by_role,
            "default_location_id": meta["default_location_id"],
        },
    )
    if invited_by_role != "company":
        _notify_company_tutor_event(
            company=company,
            notification_type="company_tutor_invited_by_director",
            title="Tutor convidado pelo Diretor de Curso",
            message=(
                f"O Diretor de Curso convidou {email} para ser tutor desta empresa."
            ),
            link="/company/tutor-invites",
            actor=actor,
        )
    return invite


def _resend_tutor_invite(invite: Invite, *, actor):
    if invite.status != Invite.STATUS_PENDING:
        raise ValidationError({"detail": "Apenas convites pendentes podem ser reenviados."})
    raw_token = secrets.token_urlsafe(32)
    invite.token_hash = Invite.hash_token(raw_token)
    invite.expires_at = timezone.now() + _TUTOR_INVITE_TTL
    invite.resend_count = (invite.resend_count or 0) + 1
    invite.save(update_fields=["token_hash", "expires_at", "resend_count"])
    meta = invite.meta or {}
    send_invitation_email(
        invite.email,
        raw_token,
        "company_tutor",
        company_name=meta.get("company_name") or "",
        location_name=meta.get("default_location_name") or "",
        position=meta.get("position") or "",
    )
    invite.sent_at = timezone.now()
    invite.save(update_fields=["sent_at"])
    domain_audit.log(
        "company_tutor_invite_resent",
        actor=actor,
        metadata={
            "invite_id": str(invite.id),
            "email": invite.email,
            "company_id": meta.get("company_id"),
        },
    )
    return invite


def _revoke_tutor_invite(invite: Invite, *, actor, actor_role: str):
    if invite.status not in {Invite.STATUS_PENDING}:
        raise ValidationError({"detail": "Apenas convites pendentes podem ser revogados."})
    invite.status = Invite.STATUS_REVOKED
    invite.save(update_fields=["status"])
    meta = invite.meta or {}
    domain_audit.log(
        "company_tutor_invite_revoked",
        actor=actor,
        metadata={
            "invite_id": str(invite.id),
            "email": invite.email,
            "company_id": meta.get("company_id"),
            "actor_role": actor_role,
            "originally_invited_by_role": meta.get("invited_by_role"),
        },
    )
    return invite


def _enable_company_tutors_with_audit(company: CompanyProfile, *, actor, source: str):
    """Flip ``uses_tutors`` to True for ``company`` and audit the change.

    Idempotent: if already True returns False (no audit).
    """

    if company.uses_tutors:
        return False
    company.uses_tutors = True
    company.save(update_fields=["uses_tutors", "updated_at"])
    domain_audit.log(
        "company_tutors_enabled",
        actor=actor,
        entity=company,
        metadata={
            "company_id": company.id,
            "source": source,
            "actor_role": getattr(actor, "role", ""),
        },
    )
    _notify_company_tutor_event(
        company=company,
        notification_type="company_tutoring_enabled_by_director",
        title="Tutoria operacional ativada",
        message=(
            "O Diretor de Curso ativou a tutoria operacional para a sua empresa."
        ),
        link="/company/dashboard",
        actor=actor,
    )
    return True


class CompanyTutorInviteViewSet(viewsets.GenericViewSet):
    """List / create / resend / revoke tutor invites for the caller's company.

    Mounted at ``/api/company/tutor-invites/``. Requires the institutional
    company account. The accept counterpart is a public ``APIView`` (see
    ``CompanyTutorInviteAcceptView``).
    """

    permission_classes = [IsAuthenticated, IsCompanyInstitutionalUser, IsApprovedCompany]
    serializer_class = CompanyTutorInviteSerializer

    def _company(self):
        return _get_company_profile_or_403(self.request)

    def get_queryset(self):
        _expire_stale_tutor_invites()
        company = self._company()
        return Invite.objects.filter(
            target_role="company_tutor",
            meta__company_id=company.id,
        ).order_by("-created_at")

    def list(self, request):
        queryset = self.get_queryset()
        status_param = (request.query_params.get("status") or "").strip().lower()
        if status_param:
            queryset = queryset.filter(status=status_param)
        page = self.paginate_queryset(queryset)
        data = CompanyTutorInviteSerializer(page if page is not None else queryset, many=True).data
        if page is not None:
            return self.get_paginated_response(data)
        return Response(data)

    def retrieve(self, request, pk=None):
        invite = self._get_invite(pk)
        return Response(CompanyTutorInviteSerializer(invite).data)

    def _get_invite(self, pk):
        company = self._company()
        try:
            return Invite.objects.get(
                pk=pk,
                target_role="company_tutor",
                meta__company_id=company.id,
            )
        except Invite.DoesNotExist:
            raise PermissionDenied("Convite não encontrado.")

    def create(self, request):
        serializer = CompanyTutorInviteCreateSerializer(
            data=request.data, context={"company": self._company()}
        )
        serializer.is_valid(raise_exception=True)
        invite = _create_tutor_invite(
            company=self._company(),
            actor=request.user,
            invited_by_role="company",
            email=serializer.validated_data["email"],
            first_name=serializer.validated_data.get("first_name") or "",
            last_name=serializer.validated_data.get("last_name") or "",
            phone=serializer.validated_data.get("phone") or "",
            position=serializer.validated_data.get("position") or "",
            default_location=serializer.validated_data.get("default_location"),
        )
        return Response(CompanyTutorInviteSerializer(invite).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="resend")
    def resend(self, request, pk=None):
        invite = self._get_invite(pk)
        _resend_tutor_invite(invite, actor=request.user)
        return Response(CompanyTutorInviteSerializer(invite).data)

    @action(detail=True, methods=["post"], url_path="revoke")
    def revoke(self, request, pk=None):
        invite = self._get_invite(pk)
        _revoke_tutor_invite(invite, actor=request.user, actor_role="company")
        return Response(CompanyTutorInviteSerializer(invite).data)


class CompanyTutorInviteAcceptView(APIView):
    """Public accept endpoint: ``POST /api/tutor-invites/accept/``.

    Body: ``{token, password, first_name?, last_name?}``. Creates the User
    (``role="company_tutor"``) + CompanyTutor for the company encoded in
    the invite metadata, then marks the invite accepted. The institutional
    company never receives the raw token.
    """

    permission_classes = [AllowAny]

    def _get_pending_invite(self, raw_token):
        token_hash = Invite.hash_token(raw_token)
        _expire_stale_tutor_invites()
        try:
            invite = Invite.objects.get(
                target_role="company_tutor",
                token_hash=token_hash,
            )
        except Invite.DoesNotExist:
            raise ValidationError({"token": "Convite inválido."})
        if invite.status != Invite.STATUS_PENDING:
            raise ValidationError({"token": f"Convite no estado {invite.status} não pode ser aceite."})
        if invite.is_expired():
            invite.status = Invite.STATUS_EXPIRED
            invite.save(update_fields=["status"])
            raise ValidationError({"token": "Convite expirado."})
        return invite

    def get(self, request):
        raw_token = (request.query_params.get("token") or "").strip()
        if not raw_token:
            raise ValidationError({"token": "Token obrigatório."})
        invite = self._get_pending_invite(raw_token)
        meta = invite.meta or {}
        location_name = meta.get("default_location_name") or ""
        location_id = meta.get("default_location_id")
        if not location_name and location_id:
            location_name = (
                CompanyLocation.objects.filter(pk=location_id)
                .values_list("name", flat=True)
                .first()
                or ""
            )
        return Response(
            {
                "email": invite.email,
                "company_name": meta.get("company_name") or "",
                "first_name": meta.get("first_name") or "",
                "last_name": meta.get("last_name") or "",
                "first_name_locked": bool(meta.get("first_name")),
                "last_name_locked": bool(meta.get("last_name")),
                "phone": meta.get("phone") or "",
                "position": meta.get("position") or "",
                "default_location": location_id,
                "default_location_name": location_name,
            }
        )

    def post(self, request):
        serializer = CompanyTutorInviteAcceptSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        raw_token = serializer.validated_data["token"]
        invite = self._get_pending_invite(raw_token)

        company_id = (invite.meta or {}).get("company_id")
        try:
            company = CompanyProfile.objects.get(pk=company_id)
        except CompanyProfile.DoesNotExist:
            raise ValidationError({"token": "Empresa associada ao convite já não existe."})

        if User.objects.filter(email__iexact=invite.email).exists():
            raise ValidationError({"email": "Já existe uma conta com este email."})

        meta = invite.meta or {}
        first_name = (meta.get("first_name") or serializer.validated_data.get("first_name") or "").strip()
        last_name = (meta.get("last_name") or serializer.validated_data.get("last_name") or "").strip()
        phone = (meta.get("phone") or "").strip()
        position = (meta.get("position") or "").strip()
        errors = {}
        if not first_name:
            errors["first_name"] = "Primeiro nome obrigatório."
        if not last_name:
            errors["last_name"] = "Apelido obrigatório."
        if not phone:
            errors["phone"] = "Telefone em falta no convite."
        if not position:
            errors["position"] = "Cargo/função em falta no convite."

        default_location = None
        default_location_id = meta.get("default_location_id")
        if default_location_id:
            default_location = CompanyLocation.objects.filter(
                pk=default_location_id, company=company
            ).first()
            if default_location is None:
                errors["default_location"] = "Unidade associada ao convite já não existe."
        elif CompanyLocation.objects.filter(company=company, is_active=True).exists():
            errors["default_location"] = "Unidade em falta no convite."
        if errors:
            raise ValidationError(errors)

        with transaction.atomic():
            username = invite.email.split("@", 1)[0] or f"tutor_{invite.pk}"
            suffix = 1
            base = username
            while User.objects.filter(username=username).exists():
                suffix += 1
                username = f"{base}{suffix}"
            user = User.objects.create(
                username=username,
                email=invite.email,
                first_name=first_name,
                last_name=last_name,
                role="company_tutor",
            )
            user.set_password(serializer.validated_data["password"])
            user.save(update_fields=["password"])
            CompanyTutor.objects.create(
                user=user,
                company=company,
                default_location=default_location,
                phone=phone,
                position=position,
                invited_by=invite.created_by,
            )
            invite.status = Invite.STATUS_ACCEPTED
            invite.accepted_at = timezone.now()
            invite.accepted_by = user
            invite.save(update_fields=["status", "accepted_at", "accepted_by"])

        invited_by_role = meta.get("invited_by_role") or "company"
        domain_audit.log(
            "company_tutor_invite_accepted",
            actor=user,
            entity=company,
            metadata={
                "invite_id": str(invite.id),
                "email": user.email,
                "company_id": company.id,
                "invited_by_role": invited_by_role,
            },
        )
        _notify_company_tutor_event(
            company=company,
            notification_type="company_tutor_activated",
            title="Tutor ativado",
            message=f"O tutor {user.get_full_name() or user.email} aceitou o convite.",
            link="/company/tutors",
            actor=user,
        )
        if invited_by_role == "company_director" and invite.created_by_id:
            create_notifications(
                recipients=[invite.created_by],
                notification_type="company_tutor_accepted_invite",
                title="Tutor aceitou o convite",
                message=(
                    f"O tutor {user.get_full_name() or user.email} aceitou o convite "
                    f"para {company.legal_name or company.trade_name or company.company_email}."
                ),
                link="/director/company-tutor-invites",
                actor=user,
                send_email=False,
            )

        return Response(
            {"detail": "Convite aceite.", "email": user.email},
            status=status.HTTP_201_CREATED,
        )


# ---------------------------------------------------------------------------
# Director-side tutor invites
# ---------------------------------------------------------------------------


def _director_visible_company_pks(request) -> set[int] | None:
    """Return company pks visible to the acting context, or ``None`` for full scope.

    Super Directors / staff see everything (``None``). Directors return a
    concrete set of pks; an empty set means "no scope, nothing visible".
    """

    user = request.user
    if not policy_roles.is_authenticated(user):
        return set()
    if user.is_staff:
        return None

    acting_context = get_request_acting_context(request, user)
    if acting_context == SUPER_DIRECTOR_CONTEXT:
        return None
    if acting_context != DIRECTOR_CONTEXT:
        return set()

    try:
        active_year = get_active_school_year()
    except Exception:
        active_year = None

    course_ids = policy.director_course_ids(
        user,
        school_year=getattr(active_year, "code", None) if active_year else None,
        request=request,
    )
    if not course_ids:
        return set()

    visible = filter_companies_for_director_visibility(
        CompanyProfile.objects.all(),
        course_ids=course_ids,
        school_year=active_year,
    )
    return set(visible.values_list("pk", flat=True))


def _resolve_company_for_director(request, company_id):
    if company_id in (None, ""):
        raise ValidationError({"company_id": "Empresa obrigatória."})
    try:
        company = CompanyProfile.objects.get(pk=company_id)
    except CompanyProfile.DoesNotExist:
        raise ValidationError({"company_id": "Empresa não encontrada."})

    if company.status != CompanyProfile.STATUS_APPROVED:
        raise ValidationError(
            {"company_id": "A empresa tem de estar aprovada antes de receber tutores."}
        )

    visible = _director_visible_company_pks(request)
    if visible is not None and company.pk not in visible:
        raise ValidationError(
            {"company_id": "A empresa não está no âmbito do Diretor de Curso."}
        )
    return company


class DirectorCompanyTutorInviteCreateSerializer(serializers.Serializer):
    """Director-origin tutor invite creation payload."""

    company_id = serializers.IntegerField()
    email = serializers.EmailField()
    first_name = serializers.CharField(max_length=150, required=True)
    last_name = serializers.CharField(max_length=150, required=True)
    phone = serializers.CharField(max_length=50, required=True)
    position = serializers.CharField(max_length=120, required=True)
    default_location = serializers.IntegerField(required=False, allow_null=True)
    confirm_enable_tutors = serializers.BooleanField(required=False, default=False)

    def validate_email(self, value):
        normalized = (value or "").strip().lower()
        if not normalized:
            raise serializers.ValidationError("Email obrigatório.")
        if User.objects.filter(email__iexact=normalized).exists():
            raise serializers.ValidationError(
                "Já existe um utilizador com este email."
            )
        return normalized

    def validate(self, attrs):
        request = self.context.get("request")
        if request is None:
            raise serializers.ValidationError("Request indisponível no contexto.")

        required = {
            "first_name": "Primeiro nome obrigatório.",
            "last_name": "Apelido obrigatório.",
            "phone": "Telefone obrigatório.",
            "position": "Cargo/função obrigatório.",
        }
        errors = {
            field: message
            for field, message in required.items()
            if not str(attrs.get(field) or "").strip()
        }
        if errors:
            raise serializers.ValidationError(errors)

        company = _resolve_company_for_director(request, attrs.get("company_id"))
        attrs["company"] = company

        location_id = attrs.get("default_location")
        location_obj = None
        if location_id:
            location_obj = CompanyLocation.objects.filter(
                pk=location_id, company=company
            ).first()
            if location_obj is None:
                raise serializers.ValidationError(
                    {"default_location": "A unidade não pertence à empresa."}
                )
        elif CompanyLocation.objects.filter(company=company, is_active=True).exists():
            raise serializers.ValidationError(
                {"default_location": "Unidade obrigatória quando a empresa tem unidades ativas."}
            )
        attrs["default_location_obj"] = location_obj

        if not company.uses_tutors and not attrs.get("confirm_enable_tutors"):
            raise serializers.ValidationError(
                {
                    "confirm_enable_tutors": (
                        "A empresa não tem tutoria operacional ativa. "
                        "Confirme a ativação para continuar."
                    ),
                    "code": "uses_tutors_disabled",
                }
            )

        _expire_stale_tutor_invites()
        if Invite.objects.filter(
            target_role="company_tutor",
            email__iexact=attrs["email"],
            status=Invite.STATUS_PENDING,
            meta__company_id=company.id,
        ).exists():
            raise serializers.ValidationError(
                {"email": "Já existe um convite pendente para este email."}
            )
        if CompanyTutor.objects.filter(
            user__email__iexact=attrs["email"], is_active=True
        ).exists():
            raise serializers.ValidationError(
                {"email": "Este email já está associado a um tutor ativo."}
            )

        return attrs


class DirectorCompanyTutorInviteViewSet(viewsets.GenericViewSet):
    """Director-side tutor invites — mounted at ``/api/director/company-tutor-invites/``.

    Mirrors the institutional company endpoint shape but scoped to the
    Director of Course's course/year visibility. Super Directors see all
    invites; institutional companies use their own endpoint.
    """

    permission_classes = [IsAuthenticated, IsDirectorOrSuperDirector]
    serializer_class = CompanyTutorInviteSerializer

    def _scope_queryset(self, queryset):
        visible = _director_visible_company_pks(self.request)
        if visible is None:
            return queryset
        if not visible:
            return queryset.none()
        return queryset.filter(meta__company_id__in=list(visible))

    def get_queryset(self):
        _expire_stale_tutor_invites()
        qs = Invite.objects.filter(target_role="company_tutor").order_by("-created_at")
        return self._scope_queryset(qs)

    def list(self, request):
        queryset = self.get_queryset()
        status_param = (request.query_params.get("status") or "").strip().lower()
        if status_param:
            queryset = queryset.filter(status=status_param)
        company_id_param = (request.query_params.get("company_id") or "").strip()
        if company_id_param:
            try:
                queryset = queryset.filter(meta__company_id=int(company_id_param))
            except (TypeError, ValueError):
                queryset = queryset.none()
        page = self.paginate_queryset(queryset)
        data = CompanyTutorInviteSerializer(page if page is not None else queryset, many=True).data
        if page is not None:
            return self.get_paginated_response(data)
        return Response(data)

    def _get_invite_in_scope(self, pk):
        try:
            invite = Invite.objects.get(pk=pk, target_role="company_tutor")
        except Invite.DoesNotExist:
            raise PermissionDenied("Convite não encontrado.")
        meta = invite.meta or {}
        company_id = meta.get("company_id")
        visible = _director_visible_company_pks(self.request)
        if visible is not None and company_id not in visible:
            raise PermissionDenied("Convite fora do âmbito.")
        return invite

    def retrieve(self, request, pk=None):
        invite = self._get_invite_in_scope(pk)
        return Response(CompanyTutorInviteSerializer(invite).data)

    def create(self, request):
        serializer = DirectorCompanyTutorInviteCreateSerializer(
            data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        company = serializer.validated_data["company"]
        location = serializer.validated_data["default_location_obj"]

        if not company.uses_tutors:
            _enable_company_tutors_with_audit(
                company, actor=request.user, source="director_tutor_invite"
            )

        invite = _create_tutor_invite(
            company=company,
            actor=request.user,
            invited_by_role="company_director",
            email=serializer.validated_data["email"],
            first_name=serializer.validated_data["first_name"],
            last_name=serializer.validated_data["last_name"],
            phone=serializer.validated_data["phone"],
            position=serializer.validated_data["position"],
            default_location=location,
        )
        return Response(CompanyTutorInviteSerializer(invite).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="resend")
    def resend(self, request, pk=None):
        invite = self._get_invite_in_scope(pk)
        _resend_tutor_invite(invite, actor=request.user)
        return Response(CompanyTutorInviteSerializer(invite).data)

    @action(detail=True, methods=["post"], url_path="revoke")
    def revoke(self, request, pk=None):
        invite = self._get_invite_in_scope(pk)
        _revoke_tutor_invite(
            invite, actor=request.user, actor_role="company_director"
        )
        return Response(CompanyTutorInviteSerializer(invite).data)

    @action(detail=False, methods=["get"], url_path="companies")
    def companies(self, request):
        """List companies visible to the director, optionally filtered.

        Used by the director-side tutor-invite UI to populate the company
        picker. Returns minimal fields + ``uses_tutors`` so the UI can
        warn before submitting. Empty list when the director has no scope.
        """

        visible = _director_visible_company_pks(self.request)
        qs = CompanyProfile.objects.filter(status=CompanyProfile.STATUS_APPROVED)
        if visible is not None:
            if not visible:
                return Response([])
            qs = qs.filter(pk__in=list(visible))
        search = (request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(legal_name__icontains=search)
                | Q(trade_name__icontains=search)
                | Q(company_email__icontains=search)
            )
        data = [
            {
                "id": item.id,
                "legal_name": item.legal_name or "",
                "trade_name": item.trade_name or "",
                "company_email": item.company_email or "",
                "uses_tutors": bool(item.uses_tutors),
            }
            for item in qs.order_by("legal_name", "trade_name")[:50]
        ]
        return Response(data)

    @action(detail=False, methods=["get"], url_path=r"companies/(?P<company_id>\d+)/locations")
    def company_locations(self, request, company_id=None):
        """Return active locations for a company within the director's scope."""

        try:
            company = CompanyProfile.objects.get(pk=company_id)
        except (CompanyProfile.DoesNotExist, ValueError, TypeError):
            raise PermissionDenied("Empresa não encontrada.")
        visible = _director_visible_company_pks(self.request)
        if visible is not None and company.pk not in visible:
            raise PermissionDenied("Empresa fora do âmbito.")
        locations = list(
            CompanyLocation.objects.filter(company=company)
            .order_by("-is_active", "name")
            .values("id", "name", "city", "is_active")
        )
        return Response(locations)
