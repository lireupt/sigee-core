from django.contrib import admin

from .models import ConsentDocument, StudentResearchConsent, UserConsentAcceptance


@admin.register(ConsentDocument)
class ConsentDocumentAdmin(admin.ModelAdmin):
    list_display = ("code", "title", "version", "is_active", "is_required", "created_at")
    list_filter = ("code", "is_active", "is_required")
    search_fields = ("title", "code", "version")
    ordering = ("code", "-created_at")
    readonly_fields = ("created_at", "updated_at")


@admin.register(UserConsentAcceptance)
class UserConsentAcceptanceAdmin(admin.ModelAdmin):
    list_display = ("user", "consent_document", "document_version", "accepted_at", "revoked_at")
    list_filter = ("consent_document__code", "revoked_at")
    search_fields = ("user__email", "consent_document__code", "consent_document__title")
    raw_id_fields = ("user", "consent_document")
    readonly_fields = ("accepted_at",)

    @admin.display(description="Versão", ordering="consent_document__version")
    def document_version(self, obj):
        return obj.consent_document.version


@admin.register(StudentResearchConsent)
class StudentResearchConsentAdmin(admin.ModelAdmin):
    list_display = ("student", "status", "guardian_name", "consent_method", "collected_at", "updated_at")
    list_filter = ("status", "consent_method")
    search_fields = ("student__email", "guardian_name", "guardian_email")
    raw_id_fields = ("student", "consent_document", "collected_by")
    readonly_fields = ("created_at", "updated_at")
