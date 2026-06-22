import logging
from django.conf import settings
from django.core.exceptions import PermissionDenied
from django import forms
from django.contrib import admin, messages
from django.contrib.admin.helpers import ActionForm
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.db import transaction
from django.utils import timezone
from .models import (
    User,
    Invitation,
    StudentInvitationData,
    CompanyProfile,
    CompanyLocation,
    CompanyTutor,
    ClassGroup,
    Course,
    CurricularYear,
    SchoolYear,
    SchoolResponsibility,
    StudentEnrollment,
    Turma,
    OperationalGroup,
    OperationalGroupMembership,
    OperationalGroupCourse,
    OperationalGroupCourseDirectorAssignment,
    DomainEvent,
    InstitutionProfile,
    RoleChangeLog,
    PasswordResetAudit,
    LoginEvent,
)
from core import audit as domain_audit
from .utils.send_invitation_email import send_invitation_email
from users.auth_utils import log_role_change
from users.services.password_reset import send_company_password_reset
from users.utils.notifications import (
    COMPANY_APPROVED_ACCOUNT,
    COMPANY_REJECTED_ACCOUNT,
    dispatch_notification,
)
from users.services.company_school_year_activation import activate_company_for_school_year, notify_company_school_year_activation
from users.utils.school_years import ActiveSchoolYearResolutionError, get_active_school_year
from users.utils.request_meta import get_client_ip

logger = logging.getLogger(__name__)


class InvitationAdminForm(forms.ModelForm):
    class Meta:
        model = Invitation
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["role"].required = True


class SchoolResponsibilityAdminForm(forms.ModelForm):
    class Meta:
        model = SchoolResponsibility
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["user"].label = "Utilizador"
        self.fields["user"].help_text = "A pessoa que passa a poder atuar neste papel escolar."
        self.fields["responsibility"].label = "Responsabilidade"
        self.fields["responsibility"].help_text = (
            "Isto atribui o papel escolar. O âmbito operacional é configurado separadamente."
        )
        self.fields["is_active"].label = "Responsabilidade ativa"
        self.fields["metadata"].help_text = "Opcional. Dados técnicos adicionais desta atribuição."


class OperationalGroupAdminForm(forms.ModelForm):
    class Meta:
        model = OperationalGroup
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["name"].label = "Nome da área de coordenação"
        self.fields["name"].help_text = "Ex.: Coordenação de Turismo."
        self.fields["description"].label = "Descrição"
        self.fields["description"].help_text = (
            "Explique o que esta área cobre. Não atribui por si só a responsabilidade de Super Diretor."
        )
        self.fields["is_active"].label = "Área ativa"
        self.fields["is_active"].help_text = "Controla se esta área pode ser usada operacionalmente."


class OperationalGroupMembershipAdminForm(forms.ModelForm):
    class Meta:
        model = OperationalGroupMembership
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["group"].label = "Âmbito operacional"
        self.fields["group"].help_text = "Escolha o âmbito onde esta pessoa passa a atuar."
        self.fields["user"].label = "Utilizador"
        self.fields["role_in_group"].label = "Função no âmbito"
        self.fields["role_in_group"].help_text = (
            "Define como a pessoa participa neste âmbito. Não substitui a responsabilidade escolar."
        )


class OperationalGroupCourseAdminForm(forms.ModelForm):
    class Meta:
        model = OperationalGroupCourse
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["group"].label = "Âmbito operacional"
        self.fields["group"].help_text = "Escolha o âmbito que passa a abranger este curso."
        self.fields["course"].label = "Curso abrangido"
        self.fields["course"].help_text = "Este curso ficará visível dentro do âmbito selecionado."
        self.fields["curricular_years"].label = "Anos de escolaridade"
        self.fields["curricular_years"].help_text = (
            "Opcional. Se ficar vazio, este curso cobre todos os anos de escolaridade."
        )


class OperationalGroupCourseDirectorAssignmentAdminForm(forms.ModelForm):
    class Meta:
        model = OperationalGroupCourseDirectorAssignment
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["group_course"].label = "Curso no âmbito"
        self.fields["curricular_year"].label = "Ano de escolaridade"
        self.fields["class_group"].label = "Turma"
        self.fields["director"].label = "Diretor responsável"
        self.fields["status"].label = "Estado"
        self.fields["is_active"].label = "Atribuição ativa"


class InvitationAdmin(admin.ModelAdmin):
    form = InvitationAdminForm
    list_display = ("email", "target_role", "role", "created_by", "accepted", "created_at", "expires_at", "revoked_at")
    search_fields = ("email",)
    readonly_fields = ("token", "expires_at", "revoked_at", "created_at")

    def save_model(self, request, obj, form, change):
        is_new = obj.pk is None
        if is_new and not getattr(settings, "LEGACY_INVITES_ENABLED", False):
            logger.warning(
                "legacy_invitation_create_attempt",
                extra={
                    "event": "legacy_invitation_create_attempt",
                    "email": obj.email,
                    "target_role": obj.target_role or obj.role,
                    "created_by": request.user.id if request.user and request.user.is_authenticated else None,
                },
            )
            raise PermissionDenied("Sistema de convites antigo desativado. Utilize o V2.")
        super().save_model(request, obj, form, change)
        if is_new and not obj.accepted:
            send_invitation_email(obj.email, obj.token, obj.target_role or obj.role)

class UserAdmin(BaseUserAdmin):
    fieldsets = BaseUserAdmin.fieldsets + (
        ("Role info", {"fields": ("role", "preferred_staff_context")}),
    )
    add_fieldsets = BaseUserAdmin.add_fieldsets + (
        ("Role info", {"fields": ("role",)}),
    )
    list_display = BaseUserAdmin.list_display + ("role", "preferred_staff_context")
    list_filter = BaseUserAdmin.list_filter + ("role", "preferred_staff_context")

    def save_model(self, request, obj, form, change):
        previous_role = None
        if change and obj.pk:
            try:
                previous_role = User.objects.get(pk=obj.pk).role
            except User.DoesNotExist:
                previous_role = None
        super().save_model(request, obj, form, change)
        if previous_role and previous_role != obj.role:
            log_role_change(obj, previous_role, obj.role, changed_by=request.user)


class CompanyProfileActionForm(ActionForm):
    rejection_reason = forms.CharField(required=False, label="Rejection reason")


@admin.register(CompanyProfile)
class CompanyProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "nif", "nome_empresa", "status", "activation_status", "profile_completed", "uses_tutors", "approved_by", "approved_at")
    list_filter = ("status", "activation_status", "tipo_validacao", "uses_tutors")
    search_fields = ("user__email", "nif", "nome_empresa", "legal_name", "trade_name", "company_email")
    actions = ["approve_companies", "reject_companies", "activate_and_notify_companies", "send_password_reset_emails"]
    action_form = CompanyProfileActionForm

    @admin.action(description="Approve selected companies")
    def approve_companies(self, request, queryset):
        now = timezone.now()
        updated = 0
        for profile in queryset:
            previous_status = profile.status
            profile.status = CompanyProfile.STATUS_APPROVED
            profile.approved_at = now
            profile.approved_by = request.user
            profile.rejection_reason = ""
            profile.save(update_fields=["status", "approved_at", "approved_by", "rejection_reason"])
            updated += 1
            if previous_status != CompanyProfile.STATUS_APPROVED:
                dispatch_notification(COMPANY_APPROVED_ACCOUNT, profile, actor=request.user)
                domain_audit.log(
                    "company_validated",
                    actor=request.user,
                    entity=profile,
                    metadata={
                        "company_profile_id": profile.id,
                        "company_name": profile.nome_empresa or profile.legal_name or "",
                        "from_status": previous_status,
                        "to_status": CompanyProfile.STATUS_APPROVED,
                        "actor_role": getattr(request.user, "role", ""),
                        "source": "admin_action",
                    },
                )
                logger.info(
                    "company_approved",
                    extra={
                        "event": "company_approved",
                        "company_profile_id": profile.id,
                        "user_id": profile.user_id,
                        "approved_by": request.user.id if request.user and request.user.is_authenticated else None,
                    },
                )
        self.message_user(request, f"{updated} companhias aprovadas.")

    @admin.action(description="Reject selected companies")
    def reject_companies(self, request, queryset):
        reason = (request.POST.get("rejection_reason") or "").strip()
        if not reason:
            reason = "Rejected via admin action."
        updated = 0
        for profile in queryset:
            previous_status = profile.status
            profile.status = CompanyProfile.STATUS_REJECTED
            profile.approved_at = None
            profile.approved_by = None
            profile.rejection_reason = reason
            profile.save(update_fields=["status", "approved_at", "approved_by", "rejection_reason"])
            updated += 1
            if previous_status != CompanyProfile.STATUS_REJECTED:
                dispatch_notification(COMPANY_REJECTED_ACCOUNT, profile, actor=request.user)
                domain_audit.log(
                    "company_validated",
                    actor=request.user,
                    entity=profile,
                    metadata={
                        "company_profile_id": profile.id,
                        "company_name": profile.nome_empresa or profile.legal_name or "",
                        "from_status": previous_status,
                        "to_status": CompanyProfile.STATUS_REJECTED,
                        "actor_role": getattr(request.user, "role", ""),
                        "source": "admin_action",
                    },
                )
                logger.info(
                    "company_rejected",
                    extra={
                        "event": "company_rejected",
                        "company_profile_id": profile.id,
                        "user_id": profile.user_id,
                        "approved_by": request.user.id if request.user and request.user.is_authenticated else None,
                        "reason": reason,
                    },
                )
        self.message_user(request, f"{updated} companhias rejeitadas.")

    @admin.action(description="Activate and notify company")
    def activate_and_notify_companies(self, request, queryset):
        try:
            active_school_year = get_active_school_year()
        except ActiveSchoolYearResolutionError:
            self.message_user(request, "Não existe um ano letivo ativo. Ative primeiro um ano letivo.", level="error")
            return
        updated = 0
        notified = 0
        for profile in queryset:
            _activation, changed = activate_company_for_school_year(
                company=profile,
                school_year=active_school_year,
                actor=request.user,
            )
            updated += 1
            if changed and notify_company_school_year_activation(activation=_activation):
                notified += 1
        self.message_user(
            request,
            f"{updated} companhias processadas para {active_school_year.code}; {notified} notificacoes enviadas.",
        )

    @admin.action(description="Send password reset email")
    def send_password_reset_emails(self, request, queryset):
        sent = 0
        for profile in queryset:
            user = profile.user
            if not user or user.role != "company":
                continue
            send_company_password_reset(
                user=user,
                request_ip=get_client_ip(request),
                triggered_by=request.user if request.user and request.user.is_authenticated else None,
                source="admin_action",
                audit=True,
            )
            sent += 1
            logger.info(
                "company_password_reset_admin",
                extra={
                    "event": "company_password_reset_admin",
                    "user_id": user.id,
                    "admin_id": request.user.id if request.user and request.user.is_authenticated else None,
                },
            )
        self.message_user(request, f"{sent} emails de reset enviados.")


@admin.register(CompanyLocation)
class CompanyLocationAdmin(admin.ModelAdmin):
    list_display = ("name", "company", "city", "is_active", "updated_at")
    list_filter = ("is_active",)
    search_fields = ("name", "company__nome_empresa", "company__legal_name", "company__trade_name", "city")
    autocomplete_fields = ("company",)
    ordering = ("company__nome_empresa", "name")


@admin.register(CompanyTutor)
class CompanyTutorAdmin(admin.ModelAdmin):
    list_display = ("user", "company", "default_location", "is_active", "updated_at")
    list_filter = ("is_active",)
    search_fields = (
        "user__email",
        "user__first_name",
        "user__last_name",
        "company__nome_empresa",
        "company__legal_name",
        "company__trade_name",
    )
    autocomplete_fields = ("user", "company", "default_location", "invited_by")
    ordering = ("company__nome_empresa", "user__email")


admin.site.register(User, UserAdmin)
admin.site.register(Invitation, InvitationAdmin)
admin.site.register(StudentInvitationData)
admin.site.register(DomainEvent)


@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "active")
    list_filter = ("active",)
    search_fields = ("name", "code")
    ordering = ("name",)


@admin.register(CurricularYear)
class CurricularYearAdmin(admin.ModelAdmin):
    list_display = ("value", "label", "is_active", "ordering", "updated_at")
    list_filter = ("is_active",)
    search_fields = ("label",)
    ordering = ("ordering", "value")


@admin.register(Turma)
class TurmaAdmin(admin.ModelAdmin):
    list_display = ("course", "code", "label", "is_active", "updated_at")
    list_filter = ("course", "is_active")
    search_fields = ("code", "label", "course__name", "course__code")
    autocomplete_fields = ("course",)
    ordering = ("course__name", "code")


@admin.register(ClassGroup)
class ClassGroupAdmin(admin.ModelAdmin):
    list_display = ("label", "school_year", "course", "turma", "curricular_year", "code", "is_active", "updated_at")
    list_filter = ("school_year", "course", "curricular_year", "is_active")
    search_fields = ("label", "code", "course__name", "course__code", "school_year__code", "turma__code")
    autocomplete_fields = ("school_year", "course", "turma")
    readonly_fields = ("code", "label")
    ordering = ("school_year__starts_on", "course__name", "curricular_year", "code")


@admin.register(SchoolResponsibility)
class SchoolResponsibilityAdmin(admin.ModelAdmin):
    form = SchoolResponsibilityAdminForm
    list_display = ("user", "responsibility_label", "is_active", "granted_at", "updated_at")
    list_filter = ("responsibility", "is_active")
    search_fields = ("user__email", "user__first_name", "user__last_name", "user__username")
    ordering = ("user__email", "responsibility")
    autocomplete_fields = ("user",)
    list_select_related = ("user",)
    fieldsets = (
        (
            "Responsabilidade escolar",
            {
                "description": (
                    "Passo 1. Atribua aqui o papel escolar base. "
                    "O âmbito operacional desse papel é configurado separadamente."
                ),
                "fields": ("user", "responsibility", "is_active", "metadata"),
            },
        ),
    )

    @admin.display(ordering="responsibility", description="Responsabilidade")
    def responsibility_label(self, obj):
        return obj.get_responsibility_display()


@admin.register(StudentEnrollment)
class StudentEnrollmentAdmin(admin.ModelAdmin):
    list_display = ("student_profile", "school_year", "course", "class_group", "class_group_ref", "curricular_year", "status", "updated_at")
    list_filter = ("school_year", "status", "course", "class_group_ref")
    search_fields = (
        "student_profile__user__email",
        "student_profile__details__full_name",
        "student_profile__student_number",
        "class_group",
    )
    autocomplete_fields = ("school_year", "course", "class_group_ref")


class OperationalGroupMembershipInline(admin.TabularInline):
    model = OperationalGroupMembership
    form = OperationalGroupMembershipAdminForm
    extra = 0
    autocomplete_fields = ("user",)
    verbose_name = "Pessoa no âmbito"
    verbose_name_plural = "Pessoas no âmbito"


class OperationalGroupCourseInline(admin.TabularInline):
    model = OperationalGroupCourse
    form = OperationalGroupCourseAdminForm
    extra = 0
    autocomplete_fields = ("course",)
    filter_horizontal = ("curricular_years",)
    verbose_name = "Curso abrangido"
    verbose_name_plural = "Cursos abrangidos"


class OperationalGroupCourseDirectorAssignmentInline(admin.TabularInline):
    model = OperationalGroupCourseDirectorAssignment
    form = OperationalGroupCourseDirectorAssignmentAdminForm
    extra = 0
    autocomplete_fields = ("curricular_year", "class_group", "director")
    verbose_name = "Diretor por turma"
    verbose_name_plural = "Diretores por turma"


@admin.register(OperationalGroupMembership)
class OperationalGroupMembershipAdmin(admin.ModelAdmin):
    form = OperationalGroupMembershipAdminForm
    list_display = ("user", "group", "role_label", "created_at", "updated_at")
    list_filter = ("role_in_group", "group")
    search_fields = (
        "user__email",
        "user__first_name",
        "user__last_name",
        "user__username",
        "group__name",
    )
    ordering = ("group__name", "role_in_group", "user__email")
    autocomplete_fields = ("user", "group")
    list_select_related = ("user", "group")
    fieldsets = (
        (
            "Participação no âmbito",
            {
                "description": (
                    "Use este registo para dizer onde a pessoa atua. "
                    "A responsabilidade de Diretor ou Super Diretor deve existir separadamente."
                ),
                "fields": ("group", "user", "role_in_group"),
            },
        ),
    )

    @admin.display(ordering="role_in_group", description="Função no âmbito")
    def role_label(self, obj):
        return obj.get_role_in_group_display()


@admin.register(OperationalGroupCourse)
class OperationalGroupCourseAdmin(admin.ModelAdmin):
    form = OperationalGroupCourseAdminForm
    list_display = ("group", "course", "created_at")
    list_filter = ("group", "course", "curricular_years")
    search_fields = ("group__name", "course__name", "course__code")
    ordering = ("group__name", "course__name")
    autocomplete_fields = ("group", "course")
    list_select_related = ("group", "course")
    filter_horizontal = ("curricular_years",)
    inlines = [OperationalGroupCourseDirectorAssignmentInline]
    fieldsets = (
        (
            "Curso abrangido pelo âmbito",
            {
                "description": "Este registo define onde o âmbito operacional se aplica. Não atribui responsabilidades a pessoas.",
                "fields": ("group", "course", "curricular_years"),
            },
        ),
    )


@admin.register(OperationalGroupCourseDirectorAssignment)
class OperationalGroupCourseDirectorAssignmentAdmin(admin.ModelAdmin):
    form = OperationalGroupCourseDirectorAssignmentAdminForm
    list_display = ("group_course", "curricular_year", "class_group", "director", "status", "is_active", "updated_at")
    list_filter = ("status", "is_active", "curricular_year", "class_group", "class_group__school_year", "group_course__course")
    search_fields = (
        "director__email",
        "director__first_name",
        "director__last_name",
        "group_course__group__name",
        "group_course__course__name",
        "group_course__course__code",
    )
    autocomplete_fields = ("group_course", "curricular_year", "class_group", "director", "replaced_by")
    list_select_related = ("group_course", "group_course__group", "group_course__course", "curricular_year", "class_group", "director")


@admin.register(OperationalGroup)
class OperationalGroupAdmin(admin.ModelAdmin):
    form = OperationalGroupAdminForm
    list_display = ("name", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("name", "description")
    ordering = ("name",)
    inlines = [OperationalGroupMembershipInline, OperationalGroupCourseInline]
    fieldsets = (
        (
            "Definição da área de coordenação",
            {
                "description": (
                    "Passo 2. A área de coordenação é permanente e está associada a um curso. "
                    "Os turmas e diretores responsáveis são definidos por ano letivo dentro do âmbito."
                ),
                "fields": ("name", "description", "is_active"),
            },
        ),
    )


@admin.register(SchoolYear)
class SchoolYearAdmin(admin.ModelAdmin):
    list_display = ("code", "starts_on", "ends_on", "status")
    list_filter = ("status",)
    search_fields = ("code",)
    ordering = ("-starts_on",)
    actions = ["set_active_year"]

    @admin.action(description="Set selected school year as active")
    def set_active_year(self, request, queryset):
        if not request.user.is_superuser:
            self.message_user(
                request,
                "Apenas superutilizadores podem ativar anos letivos.",
                level=messages.ERROR,
            )
            raise PermissionDenied("Apenas superutilizadores podem ativar anos letivos.")
        target = queryset.order_by("-starts_on").first()
        if not target:
            self.message_user(request, "Nenhum ano letivo selecionado.")
            return
        with transaction.atomic():
            closed_years = list(
                SchoolYear.objects.select_for_update().exclude(pk=target.pk).filter(
                    status=SchoolYear.STATUS_ACTIVE
                )
            )
            for closed in closed_years:
                old_status = closed.status
                closed.status = SchoolYear.STATUS_CLOSED
                closed.save(update_fields=["status"])
                domain_audit.log(
                    "school_year_closed",
                    actor=request.user,
                    entity=closed,
                    school_year=closed,
                    metadata={"from_status": old_status, "to_status": SchoolYear.STATUS_CLOSED},
                )
            if target.status != SchoolYear.STATUS_ACTIVE:
                old_status = target.status
                target.status = SchoolYear.STATUS_ACTIVE
                target.save(update_fields=["status"])
                domain_audit.log(
                    "school_year_activated",
                    actor=request.user,
                    entity=target,
                    school_year=target,
                    metadata={"from_status": old_status, "to_status": SchoolYear.STATUS_ACTIVE},
                )
        self.message_user(request, f"Ano letivo ativo definido para {target.code}.")


@admin.register(RoleChangeLog)
class RoleChangeLogAdmin(admin.ModelAdmin):
    list_display = ("user", "old_role", "new_role", "changed_by", "created_at")
    list_filter = ("old_role", "new_role")
    search_fields = ("user__email", "changed_by__email")
    readonly_fields = ("user", "old_role", "new_role", "changed_by", "created_at")


@admin.register(PasswordResetAudit)
class PasswordResetAuditAdmin(admin.ModelAdmin):
    list_display = ("user", "triggered_by", "source", "request_ip", "created_at")
    list_filter = ("source",)
    search_fields = ("user__email", "triggered_by__email")
    readonly_fields = ("user", "triggered_by", "source", "request_ip", "created_at")


@admin.register(LoginEvent)
class LoginEventAdmin(admin.ModelAdmin):
    list_display = ("user", "method", "success", "ip_address", "timestamp")
    list_filter = ("method", "success", "timestamp")
    search_fields = ("user__email",)
    readonly_fields = ("user", "method", "success", "failure_reason", "ip_address", "user_agent", "source", "timestamp")


@admin.register(InstitutionProfile)
class InstitutionProfileAdmin(admin.ModelAdmin):
    list_display = ("institution_name", "short_name", "institutional_email", "support_email", "website", "updated_at")
    search_fields = ("institution_name", "short_name", "institutional_email", "support_email")
    readonly_fields = ("updated_at",)
