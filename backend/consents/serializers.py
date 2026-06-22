from __future__ import annotations

from rest_framework import serializers

from core.security.uploads import validate_office_document_upload

from .models import ConsentDocument, StudentResearchConsent, UserConsentAcceptance


class ConsentDocumentSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = ConsentDocument
        fields = ["id", "code", "title", "description", "content", "version"]


class AcceptedConsentSerializer(serializers.ModelSerializer):
    """One accepted consent shown in the adult's profile for later review."""

    id = serializers.IntegerField(source="consent_document.id", read_only=True)
    acceptance_id = serializers.IntegerField(source="id", read_only=True)
    code = serializers.CharField(source="consent_document.code", read_only=True)
    title = serializers.CharField(source="consent_document.title", read_only=True)
    description = serializers.CharField(source="consent_document.description", read_only=True)
    content = serializers.CharField(source="consent_document.content", read_only=True)
    version = serializers.CharField(source="consent_document.version", read_only=True)

    class Meta:
        model = UserConsentAcceptance
        fields = [
            "id",
            "acceptance_id",
            "code",
            "title",
            "description",
            "content",
            "version",
            "accepted_at",
        ]


class StudentResearchConsentReadSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    consent_method_display = serializers.CharField(source="get_consent_method_display", read_only=True)
    consent_document = ConsentDocumentSummarySerializer(read_only=True)
    document_file = serializers.SerializerMethodField()
    document_filename = serializers.SerializerMethodField()
    collected_by = serializers.SerializerMethodField()

    class Meta:
        model = StudentResearchConsent
        fields = [
            "id",
            "status",
            "status_display",
            "guardian_name",
            "guardian_email",
            "guardian_phone",
            "consent_method",
            "consent_method_display",
            "document_file",
            "document_filename",
            "collected_by",
            "collected_at",
            "notes",
            "consent_document",
            "created_at",
            "updated_at",
        ]

    def get_document_file(self, obj):
        if not obj.document_file:
            return None
        request = self.context.get("request")
        url = obj.document_file.url
        return request.build_absolute_uri(url) if request else url

    def get_document_filename(self, obj):
        if not obj.document_file:
            return None
        return obj.document_file.name.rsplit("/", 1)[-1]

    def get_collected_by(self, obj):
        if not obj.collected_by:
            return None
        user = obj.collected_by
        name = (user.get_full_name() or "").strip() or user.email
        return {"id": user.id, "name": name, "email": user.email}


class StudentResearchConsentWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = StudentResearchConsent
        fields = [
            "status",
            "guardian_name",
            "guardian_email",
            "guardian_phone",
            "consent_method",
            "document_file",
            "collected_at",
            "notes",
        ]
        extra_kwargs = {
            "guardian_name": {"required": False},
            "guardian_email": {"required": False},
            "guardian_phone": {"required": False},
            "consent_method": {"required": False},
            "document_file": {"required": False},
            "collected_at": {"required": False, "allow_null": True},
            "notes": {"required": False},
            "status": {"required": False},
        }

    def validate_document_file(self, value):
        if value in (None, ""):
            return value
        # Reuse the centralised upload pipeline (extension/MIME/signature/size).
        return validate_office_document_upload(value)
