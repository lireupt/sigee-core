from __future__ import annotations

from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.policies import roles as policy_roles
from core.policies.scopes import require_student_in_scope
from users.models import User
from users.utils.request_meta import get_client_ip, get_user_agent

from .models import ConsentDocument, StudentResearchConsent, UserConsentAcceptance
from .permissions import can_manage_student_research_consent
from .serializers import (
    AcceptedConsentSerializer,
    StudentResearchConsentReadSerializer,
    StudentResearchConsentWriteSerializer,
)
from .services import (
    GUARDIAN_STATUS_TEXT,
    build_user_consent_state,
    is_adult_user,
    is_student_user,
    pending_required_consents_for_user,
    resolve_student_guardian_status,
    serialize_pending_document,
)
from .constants import STUDENT_GUARDIAN_AUTHORIZATION_CODE


class ConsentPendingView(APIView):
    """GET /api/consents/pending/ — consents pending for the current user.

    Adults receive their pending mandatory consents and a blocking flag.
    Students always receive a non-blocking payload plus the informative
    guardian-authorization status.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(build_user_consent_state(request.user))


class ConsentAcceptView(APIView):
    """POST /api/consents/<id>/accept/ — only adults accept mandatory consents."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk: int):
        user = request.user
        if not is_adult_user(user):
            return Response(
                {"detail": "Apenas utilizadores adultos podem aceitar consentimentos digitais."},
                status=status.HTTP_403_FORBIDDEN,
            )

        document = get_object_or_404(ConsentDocument, pk=pk)
        if not (document.is_active and document.is_required and document.applies_to_adults):
            return Response(
                {"detail": "Este consentimento não está disponível para aceitação."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        UserConsentAcceptance.objects.update_or_create(
            user=user,
            consent_document=document,
            defaults={
                "accepted_at": timezone.now(),
                "accepted_ip": get_client_ip(request),
                "accepted_user_agent": get_user_agent(request),
                "revoked_at": None,
            },
        )
        return Response(build_user_consent_state(user))


class ProfileConsentsView(APIView):
    """GET /api/profile/consents/ — adults review their accepted consents."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        if not is_adult_user(user):
            # Students/others have no adult consents to review; never error.
            return Response(
                {
                    "accepted": [],
                    "pending": [],
                    "student_guardian_consent_status": resolve_student_guardian_status(user),
                }
            )

        acceptances = (
            UserConsentAcceptance.objects.filter(user=user, revoked_at__isnull=True)
            .select_related("consent_document")
            .order_by("-accepted_at")
        )
        accepted = AcceptedConsentSerializer(acceptances, many=True, context={"request": request}).data
        pending = [serialize_pending_document(doc) for doc in pending_required_consents_for_user(user)]
        return Response({"accepted": accepted, "pending": pending})


def _resolve_guardian_document() -> ConsentDocument | None:
    return (
        ConsentDocument.objects.filter(code=STUDENT_GUARDIAN_AUTHORIZATION_CODE, is_active=True)
        .order_by("-created_at")
        .first()
        or ConsentDocument.objects.filter(code=STUDENT_GUARDIAN_AUTHORIZATION_CODE)
        .order_by("-created_at")
        .first()
    )


class StudentResearchConsentView(APIView):
    """Manage the documental guardian authorization of a student.

    GET    — managers (scoped) and the student themselves (read-only status).
    POST/PATCH — managers only (scoped). Never affects student access.
    """

    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def _get_student(self, student_id: int) -> User:
        return get_object_or_404(User, pk=student_id, role="student")

    def _is_self(self, request, student: User) -> bool:
        return is_student_user(request.user) and request.user.id == student.id

    def _ensure_can_manage(self, request, student: User):
        if not can_manage_student_research_consent(request):
            self.permission_denied(request, message="Sem permissões para gerir este consentimento.")
        # Admin / platform_admin bypass course scope; DC/SuperDC are scoped.
        if policy_roles.is_admin(request.user) or policy_roles.is_platform_admin(request.user):
            return
        require_student_in_scope(student, request.user, request=request)

    def _student_payload(self, student: User) -> dict:
        name = (student.get_full_name() or "").strip() or student.email
        return {"id": student.id, "name": name, "email": student.email}

    def _record_payload(self, request, student: User, record: StudentResearchConsent | None) -> dict:
        base = {
            "student": self._student_payload(student),
            "informative_text": GUARDIAN_STATUS_TEXT,
            "blocks_access": False,
        }
        if record is None:
            status_value = resolve_student_guardian_status(student) or StudentResearchConsent.STATUS_NOT_REQUIRED
            base.update(
                {
                    "exists": False,
                    "status": status_value,
                    "guardian_name": "",
                    "guardian_email": "",
                    "guardian_phone": "",
                    "consent_method": "",
                    "document_file": None,
                    "document_filename": None,
                    "collected_by": None,
                    "collected_at": None,
                    "notes": "",
                    "consent_document": None,
                }
            )
            return base
        data = StudentResearchConsentReadSerializer(record, context={"request": request}).data
        base.update(data)
        base["exists"] = True
        return base

    def get(self, request, student_id: int):
        student = self._get_student(student_id)
        record = (
            StudentResearchConsent.objects.filter(
                student=student, consent_document__code=STUDENT_GUARDIAN_AUTHORIZATION_CODE
            )
            .select_related("consent_document", "collected_by")
            .order_by("-updated_at")
            .first()
        )

        if self._is_self(request, student):
            # Students see only a simple, non-blocking status.
            status_value = (
                record.status if record else (resolve_student_guardian_status(student) or StudentResearchConsent.STATUS_NOT_REQUIRED)
            )
            return Response(
                {
                    "status": status_value,
                    "informative_text": GUARDIAN_STATUS_TEXT,
                    "blocks_access": False,
                }
            )

        self._ensure_can_manage(request, student)
        return Response(self._record_payload(request, student, record))

    def _upsert(self, request, student_id: int, *, partial: bool):
        student = self._get_student(student_id)
        if self._is_self(request, student):
            # A student can never alter their own guardian authorization.
            self.permission_denied(
                request,
                message="O aluno não pode alterar a autorização do Encarregado de Educação.",
            )
        self._ensure_can_manage(request, student)

        document = _resolve_guardian_document()
        if document is None:
            return Response(
                {"detail": "Nenhum documento de autorização parental ativo está configurado."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        record = StudentResearchConsent.objects.filter(
            student=student, consent_document=document
        ).first()

        serializer = StudentResearchConsentWriteSerializer(
            instance=record, data=request.data, partial=partial or record is not None
        )
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        if record is None:
            record = StudentResearchConsent(student=student, consent_document=document)

        for field, value in data.items():
            setattr(record, field, value)

        # Track who/when the documentation was collected.
        marks_collected = record.status == StudentResearchConsent.STATUS_COLLECTED or bool(data.get("document_file"))
        if marks_collected and record.collected_at is None:
            record.collected_by = request.user
            record.collected_at = timezone.now()
        elif record.collected_at is not None and record.collected_by is None:
            record.collected_by = request.user

        record.save()
        return Response(
            self._record_payload(request, student, record),
            status=status.HTTP_200_OK if partial else status.HTTP_201_CREATED,
        )

    def post(self, request, student_id: int):
        return self._upsert(request, student_id, partial=False)

    def patch(self, request, student_id: int):
        return self._upsert(request, student_id, partial=True)
