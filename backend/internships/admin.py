from django.contrib import admin

from .models import (
    AssignmentDocument,
    CandidateApplication,
    DocumentTemplate,
    FinalEvaluationPolicy,
    GeneratedAssignmentDocument,
    Internship,
    InternshipAssignment,
    InternshipDailyLog,
    InternshipDailyLogEntry,
    InternshipDailyLogEvidence,
    InternshipDailyLogReminder,
    InternshipDailySummaryReport,
    InternshipExpectedDayException,
    InternshipExpectedDayExceptionAttachment,
    InternshipExpectedLogDay,
    InternshipFinalEvaluation,
    InternshipOffer,
    InternshipPlacement,
    InternshipScheduleDay,
)


@admin.register(InternshipOffer)
class InternshipOfferAdmin(admin.ModelAdmin):
    list_display = ["title", "company", "status", "vacancies", "created_at"]
    list_filter = ["status", "created_at", "company"]
    search_fields = ["title", "company__legal_name", "company__trade_name", "company__nome_empresa"]


@admin.register(InternshipPlacement)
class InternshipPlacementAdmin(admin.ModelAdmin):
    list_display = ["student", "offer", "status", "start_date", "end_date", "created_at"]
    list_filter = ["status", "start_date", "end_date"]
    search_fields = ["student__username", "offer__title", "company__legal_name", "company__trade_name", "company__nome_empresa"]


class InternshipScheduleDayInline(admin.TabularInline):
    model = InternshipScheduleDay
    extra = 0
    fields = ["phase", "weekday", "expected_hours", "is_active", "created_at", "updated_at"]
    readonly_fields = ["created_at", "updated_at"]


@admin.register(Internship)
class InternshipAdmin(admin.ModelAdmin):
    list_display = ["title", "company", "status", "school_year", "slots", "created_at"]
    list_filter = ["status", "company", "school_year", "created_at"]
    search_fields = ["title", "company__legal_name", "company__trade_name", "company__nome_empresa"]
    inlines = [InternshipScheduleDayInline]


@admin.register(InternshipScheduleDay)
class InternshipScheduleDayAdmin(admin.ModelAdmin):
    list_display = ["internship", "phase", "weekday", "expected_hours", "is_active", "updated_at"]
    list_filter = ["phase", "weekday", "is_active"]
    search_fields = ["internship__title", "internship__company__legal_name", "internship__company__trade_name"]


@admin.register(InternshipAssignment)
class InternshipAssignmentAdmin(admin.ModelAdmin):
    list_display = ["internship", "student_email", "school_year_code", "status", "proposed_at"]
    list_filter = ["status", "proposed_at"]
    search_fields = ["internship__title", "enrollment__student_profile__user__username", "enrollment__student_profile__user__email"]

    def student_email(self, obj):
        user = getattr(getattr(getattr(obj, "enrollment", None), "student_profile", None), "user", None)
        return getattr(user, "email", "")

    def school_year_code(self, obj):
        school_year = getattr(getattr(obj, "enrollment", None), "school_year", None)
        return getattr(school_year, "code", "")


@admin.register(InternshipFinalEvaluation)
class InternshipFinalEvaluationAdmin(admin.ModelAdmin):
    list_display = [
        "assignment",
        "status",
        "tutor_name",
        "attitudes_average",
        "knowledge_capabilities_average",
        "final_grade",
        "company_submitted_at",
        "reviewed_at",
        "finalized_at",
    ]
    list_filter = ["status", "company_submitted_at", "reviewed_at", "finalized_at"]
    search_fields = [
        "assignment__id",
        "assignment__internship__title",
        "assignment__enrollment__student_profile__user__email",
        "assignment__enrollment__student_profile__user__username",
        "tutor_name",
        "orientador_name",
    ]


@admin.register(FinalEvaluationPolicy)
class FinalEvaluationPolicyAdmin(admin.ModelAdmin):
    list_display = [
        "course",
        "school_year",
        "attitudes_weight",
        "knowledge_capabilities_weight",
        "is_active",
        "updated_at",
    ]
    list_filter = ["school_year", "is_active", "course"]
    search_fields = ["course__name", "course__code", "school_year__code"]


@admin.register(DocumentTemplate)
class DocumentTemplateAdmin(admin.ModelAdmin):
    list_display = ["code", "name", "course", "school_year", "is_required", "is_active", "created_at"]
    list_filter = ["is_required", "is_active", "course", "school_year"]
    search_fields = ["code", "name"]
    autocomplete_fields = ["course", "school_year", "created_by"]


@admin.register(AssignmentDocument)
class AssignmentDocumentAdmin(admin.ModelAdmin):
    list_display = ["name", "assignment", "status", "uploaded_at", "reviewed_at"]
    list_filter = ["status"]
    search_fields = ["name"]
    autocomplete_fields = ["assignment", "template", "uploaded_by", "reviewed_by"]


@admin.register(GeneratedAssignmentDocument)
class GeneratedAssignmentDocumentAdmin(admin.ModelAdmin):
    list_display = ["document_type", "assignment", "source_status", "is_current", "generated_at"]
    list_filter = ["document_type", "source_status", "is_current"]
    search_fields = ["assignment__id", "assignment__internship__title"]
    autocomplete_fields = ["assignment", "generated_by"]


@admin.register(CandidateApplication)
class CandidateApplicationAdmin(admin.ModelAdmin):
    list_display = ["internship_offer", "student_email", "school_year", "status", "created_at"]
    list_filter = ["status", "school_year", "created_at"]
    search_fields = ["student__email", "student__username", "internship_offer__title"]

    def student_email(self, obj):
        return getattr(getattr(obj, "student", None), "email", "")


@admin.register(InternshipDailyLog)
class InternshipDailyLogAdmin(admin.ModelAdmin):
    list_display = ["assignment", "student_email", "company", "school_year", "status", "submitted_hours", "approved_hours"]
    list_filter = ["status", "school_year", "company"]
    search_fields = [
        "assignment__internship__title",
        "student__email",
        "student__username",
        "company__legal_name",
        "company__trade_name",
        "company__nome_empresa",
    ]

    def student_email(self, obj):
        return getattr(getattr(obj, "student", None), "email", "")


@admin.register(InternshipDailyLogEntry)
class InternshipDailyLogEntryAdmin(admin.ModelAdmin):
    list_display = ["assignment", "student_email", "company_name", "entry_date", "hours", "status", "reviewed_by"]
    list_filter = ["status", "entry_date", "daily_log__company"]
    search_fields = [
        "assignment__internship__title",
        "daily_log__student__email",
        "daily_log__student__username",
        "daily_log__company__legal_name",
        "daily_log__company__trade_name",
        "daily_log__company__nome_empresa",
        "activities_summary",
    ]

    def student_email(self, obj):
        return getattr(getattr(getattr(obj, "daily_log", None), "student", None), "email", "")

    def company_name(self, obj):
        company = getattr(getattr(obj, "daily_log", None), "company", None)
        return getattr(company, "legal_name", "") or getattr(company, "trade_name", "") or getattr(company, "nome_empresa", "")


@admin.register(InternshipDailyLogEvidence)
class InternshipDailyLogEvidenceAdmin(admin.ModelAdmin):
    list_display = ["entry", "student_email", "company_name", "file_type", "uploaded_by", "created_at"]
    list_filter = ["file_type", "created_at", "entry__daily_log__company"]
    search_fields = [
        "entry__assignment__internship__title",
        "entry__daily_log__student__email",
        "entry__daily_log__student__username",
        "entry__daily_log__company__legal_name",
        "entry__daily_log__company__trade_name",
        "entry__daily_log__company__nome_empresa",
        "caption",
    ]

    def student_email(self, obj):
        return getattr(getattr(getattr(getattr(obj, "entry", None), "daily_log", None), "student", None), "email", "")

    def company_name(self, obj):
        company = getattr(getattr(getattr(obj, "entry", None), "daily_log", None), "company", None)
        return getattr(company, "legal_name", "") or getattr(company, "trade_name", "") or getattr(company, "nome_empresa", "")


@admin.register(InternshipExpectedLogDay)
class InternshipExpectedLogDayAdmin(admin.ModelAdmin):
    list_display = ["assignment", "expected_date", "expected_hours", "status", "entry"]
    list_filter = ["status", "expected_date", "assignment"]
    search_fields = [
        "assignment__id",
        "assignment__internship__title",
        "assignment__enrollment__student_profile__user__email",
        "assignment__enrollment__student_profile__user__username",
    ]


@admin.register(InternshipExpectedDayException)
class InternshipExpectedDayExceptionAdmin(admin.ModelAdmin):
    list_display = ["expected_day", "exception_type", "reason_code", "status", "submitted_by", "reviewed_by", "submitted_at"]
    list_filter = ["exception_type", "reason_code", "status", "submitted_at"]
    search_fields = [
        "expected_day__assignment__id",
        "expected_day__assignment__internship__title",
        "expected_day__assignment__enrollment__student_profile__user__email",
        "expected_day__assignment__enrollment__student_profile__user__username",
        "student_note",
        "director_decision_note",
    ]


@admin.register(InternshipExpectedDayExceptionAttachment)
class InternshipExpectedDayExceptionAttachmentAdmin(admin.ModelAdmin):
    list_display = ["exception", "uploaded_by", "created_at"]
    list_filter = ["created_at"]
    search_fields = [
        "exception__expected_day__assignment__id",
        "exception__expected_day__assignment__internship__title",
        "exception__expected_day__assignment__enrollment__student_profile__user__email",
        "exception__expected_day__assignment__enrollment__student_profile__user__username",
    ]


@admin.register(InternshipDailyLogReminder)
class InternshipDailyLogReminderAdmin(admin.ModelAdmin):
    list_display = ["student", "assignment", "reminder_type", "missing_count", "sent_at", "status"]
    list_filter = ["reminder_type", "status", "sent_at"]
    search_fields = [
        "student__email",
        "student__username",
        "assignment__id",
        "assignment__internship__title",
        "assignment__enrollment__student_profile__user__email",
    ]


@admin.register(InternshipDailySummaryReport)
class InternshipDailySummaryReportAdmin(admin.ModelAdmin):
    list_display = ["assignment", "status", "submitted_at", "reviewed_at", "source_entry_count", "source_approved_hours"]
    list_filter = ["status", "submitted_at", "reviewed_at"]
    search_fields = [
        "assignment__id",
        "assignment__internship__title",
        "assignment__enrollment__student_profile__user__email",
        "assignment__enrollment__student_profile__user__username",
    ]
