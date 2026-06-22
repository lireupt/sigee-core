from django.contrib.auth.models import AbstractUser
from django.db import models
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.utils import timezone
from django.db.models.functions import Coalesce
import hashlib
import secrets
import uuid
from datetime import timedelta
from pathlib import Path

from users.services.notification_types import NotificationType


ALLOWED_LOGO_EXTENSIONS = ["png", "jpg", "jpeg", "webp"]
SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES = {1, 2, 3}


def company_logo_upload_to(_instance, filename):
    suffix = Path(filename or "").suffix.lower() or ".png"
    return f"company_logos/{uuid.uuid4().hex}{suffix}"

# ----------------------------
# Modelo base de utilizador
# ----------------------------

class User(AbstractUser):
    # Legacy runtime role. This still drives current authorization and UI
    # behavior, even though school-side responsibilities and scope can already
    # exist in separate relations. Future phases will introduce a distinct
    # acting-context layer on top of the base identity.
    #
    # Email is intentionally not unique yet because legacy data still contains
    # duplicates in production-like snapshots. Use `audit_user_duplicates`
    # before introducing the final DB uniqueness constraint.
    ROLE_CHOICES = [
        ("student", "Student"),
        ("director", "Course Director"),
        ("super_director", "Super Director"),
        ("platform_admin", "Platform Admin"),
        ("company", "Company"),
        ("company_tutor", "Company Tutor"),
        ("staff_technician", "Staff/Technician"),
    ]

    role = models.CharField(
        max_length=20,
        choices=ROLE_CHOICES,
        default="company",
        blank=False,
    )
    preferred_staff_context = models.CharField(
        max_length=32,
        choices=[
            ("director", "Course Director"),
            ("super_director", "Super Director"),
        ],
        null=True,
        blank=True,
        default=None,
    )
    picture = models.URLField(max_length=500, blank=True, null=True)

    def save(self, *args, **kwargs):
        self.email = (self.email or "").strip().lower()
        return super().save(*args, **kwargs)


class RoleChangeLog(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="role_change_logs")
    old_role = models.CharField(max_length=20, choices=User.ROLE_CHOICES)
    new_role = models.CharField(max_length=20, choices=User.ROLE_CHOICES)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="role_changes_made",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.user} {self.old_role} -> {self.new_role} em {self.created_at}"


class SchoolResponsibility(models.Model):
    """Additive school-staff responsibility storage.

    This model is intentionally separate from ``User.role``:
    - ``User.role`` remains the current runtime identity switch.
    - ``SchoolResponsibility`` records which school-side responsibilities the
      person holds so future phases can introduce explicit acting-context
      selection without losing historical assignments.
    """

    RESPONSIBILITY_DIRECTOR = "director"
    RESPONSIBILITY_SUPER_DIRECTOR = "super_director"
    RESPONSIBILITY_CHOICES = [
        (RESPONSIBILITY_DIRECTOR, "Course Director"),
        (RESPONSIBILITY_SUPER_DIRECTOR, "Super Director"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="school_responsibilities",
    )
    responsibility = models.CharField(max_length=32, choices=RESPONSIBILITY_CHOICES)
    is_active = models.BooleanField(default=True)
    metadata = models.JSONField(default=dict, blank=True)
    granted_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "responsibility"],
                name="uniq_school_responsibility_user_code",
            ),
        ]
        indexes = [
            models.Index(fields=["responsibility", "is_active"]),
            models.Index(fields=["user", "is_active"]),
        ]

    def __str__(self):
        state = "active" if self.is_active else "inactive"
        return f"{self.user.email} -> {self.responsibility} ({state})"

# ----------------------------
# Convite
# ----------------------------

class Invitation(models.Model):
    ROLE_CHOICES = [
        ("student", "Student"),
        ("director", "Director"),
        ("super_director", "Super Director"),
        ("company", "Company"),
        ("staff_technician", "Staff/Technician"),
    ]
    TARGET_ROLE_CHOICES = [
        ("student", "Student"),
        ("course_director", "Course Director"),
        ("super_director", "Super Director"),
        ("company", "Company"),
        ("staff_technician", "Staff/Technician"),
    ]

    email = models.EmailField()
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, blank=False)
    target_role = models.CharField(max_length=20, choices=TARGET_ROLE_CHOICES, blank=True, default="")
    token = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    token_hash = models.CharField(max_length=64, unique=True, db_index=True, null=True, blank=True)
    accepted = models.BooleanField(default=False)
    expires_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="invitations_created",
    )

    def __str__(self):
        return f"{self.email} ({self.target_role or self.role})"

    @staticmethod
    def _map_role_to_target(role: str) -> str:
        if role == "director":
            return "course_director"
        return role

    @staticmethod
    def _map_target_to_role(target_role: str) -> str:
        if target_role == "course_director":
            return "director"
        return target_role

    def save(self, *args, **kwargs):
        if self.target_role and not self.role:
            self.role = self._map_target_to_role(self.target_role)
        if self.role and not self.target_role:
            self.target_role = self._map_role_to_target(self.role)
        if not self.expires_at:
            self.expires_at = timezone.now() + timedelta(days=7)
        if self.accepted is None:
            self.accepted = False
        if self.revoked_at is None:
            # Explicitly keep as None when not revoked
            self.revoked_at = None
        if not self.token_hash and self.token:
            self.token_hash = self.hash_token(self.token)
        super().save(*args, **kwargs)

    @staticmethod
    def hash_token(raw_token: str) -> str:
        return hashlib.sha256(str(raw_token).encode("utf-8")).hexdigest()


class InvitationCourse(models.Model):
    invitation = models.ForeignKey(
        "users.Invitation",
        on_delete=models.CASCADE,
        related_name="invitation_courses",
    )
    course = models.ForeignKey(
        "users.Course",
        on_delete=models.CASCADE,
        related_name="invitation_courses",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["invitation", "course"], name="uniq_invitation_course"),
        ]

    def __str__(self):
        return f"{self.invitation.email} -> {self.course}"


# ----------------------------
# Convite (novo fluxo diretor -> estudante)
# ----------------------------

class Invite(models.Model):
    ROLE_CHOICES = [
        ("student", "Student"),
        ("director", "Director"),
        ("course_director", "Course Director"),
        ("staff_technician", "Staff Technician"),
        ("company_tutor", "Company Tutor"),
    ]
    TARGET_ROLE_CHOICES = [
        ("student", "Student"),
        ("course_director", "Course Director"),
        ("staff_technician", "Staff Technician"),
        ("company_tutor", "Company Tutor"),
    ]

    STATUS_PENDING = "pending"
    STATUS_ACCEPTED = "accepted"
    STATUS_EXPIRED = "expired"
    STATUS_REVOKED = "revoked"
    STATUS_FAILED = "failed"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_ACCEPTED, "Accepted"),
        (STATUS_EXPIRED, "Expired"),
        (STATUS_REVOKED, "Revoked"),
        (STATUS_FAILED, "Failed"),
    ]
    ACTIVE_INVITE_STATUSES = (STATUS_PENDING,)
    INACTIVE_INVITE_STATUSES = (STATUS_ACCEPTED, STATUS_EXPIRED, STATUS_REVOKED, STATUS_FAILED)

    id = models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True)
    email = models.EmailField(db_index=True)
    email_normalized = models.CharField(max_length=254, db_index=True, blank=True)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES)
    target_role = models.CharField(max_length=20, choices=TARGET_ROLE_CHOICES, blank=True, default="")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    token_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    scope_course = models.ForeignKey(
        "users.Course",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="invite_scope_courses",
    )
    scope_school_year = models.CharField(max_length=20, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="invites_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    accepted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="invites_accepted",
    )
    resend_count = models.PositiveIntegerField(default=0)
    meta = models.JSONField(default=dict, blank=True)
    batch_id = models.CharField(max_length=64, null=True, blank=True, db_index=True)
    error_reason = models.TextField(blank=True, null=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            # Uniqueness key for active V2 invites:
            # (email_normalized, target_role, scope_course, scope_school_year) while status is active.
            models.UniqueConstraint(
                models.F("email_normalized"),
                models.F("target_role"),
                Coalesce(models.F("scope_course_id"), models.Value(0)),
                models.F("scope_school_year"),
                condition=models.Q(status="pending"),
                name="uniq_active_invite_scope_v2",
            ),
        ]
        indexes = [
            models.Index(fields=["email", "status"]),
            models.Index(fields=["status"]),
            models.Index(fields=["scope_course", "scope_school_year"]),
            models.Index(fields=["batch_id", "status"]),
        ]

    def __str__(self):
        return f"{self.email} ({self.role})"

    @staticmethod
    def hash_token(raw_token: str) -> str:
        salted = f"{raw_token}{settings.SECRET_KEY}"
        return hashlib.sha256(salted.encode("utf-8")).hexdigest()

    def is_expired(self) -> bool:
        return self.expires_at <= timezone.now()

    def save(self, *args, **kwargs):
        normalized_email = (self.email or "").strip().lower()
        self.email = normalized_email
        self.email_normalized = normalized_email
        if not self.target_role:
            self.target_role = "course_director" if self.role == "director" else self.role

        if self.target_role == "student":
            meta = self.meta or {}
            meta_course_id = (meta.get("course_id") or "").strip()
            if not self.scope_course_id and meta_course_id.isdigit():
                self.scope_course_id = int(meta_course_id)
            if not self.scope_school_year:
                self.scope_school_year = (meta.get("school_year") or "").strip()

        self.scope_school_year = (self.scope_school_year or "").strip()
        return super().save(*args, **kwargs)


class InviteCourse(models.Model):
    invite = models.ForeignKey(
        "users.Invite",
        on_delete=models.CASCADE,
        related_name="invite_courses",
    )
    course = models.ForeignKey(
        "users.Course",
        on_delete=models.CASCADE,
        related_name="invite_courses",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["invite", "course"], name="uniq_invite_course"),
        ]

    def __str__(self):
        return f"{self.invite.email} -> {self.course}"

# ----------------------------
# Password reset (empresa)
# ----------------------------

class PasswordResetToken(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="password_reset_tokens",
    )
    token_hash = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    request_ip = models.GenericIPAddressField(null=True, blank=True)
    attempts_count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "created_at"]),
            models.Index(fields=["expires_at"]),
        ]

    @staticmethod
    def hash_token(raw_token: str) -> str:
        salted = f"{raw_token}{settings.SECRET_KEY}"
        return hashlib.sha256(salted.encode("utf-8")).hexdigest()

    @classmethod
    def issue_for_user(cls, user, request_ip=None, ttl=None):
        if ttl is None:
            ttl = getattr(settings, "COMPANY_PASSWORD_RESET_TOKEN_TTL", timedelta(hours=1))
        raw_token = secrets.token_urlsafe(32)
        token_hash = cls.hash_token(raw_token)
        expires_at = timezone.now() + ttl
        token = cls.objects.create(
            user=user,
            token_hash=token_hash,
            expires_at=expires_at,
            request_ip=request_ip,
        )
        return raw_token, token

    def is_expired(self) -> bool:
        return self.expires_at <= timezone.now()


class PasswordResetAudit(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="password_reset_audits",
    )
    triggered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="password_reset_actions",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    request_ip = models.GenericIPAddressField(null=True, blank=True)
    source = models.CharField(max_length=64)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "created_at"]),
            models.Index(fields=["source"]),
        ]


class LoginEvent(models.Model):
    METHOD_PASSWORD = "password"
    METHOD_GOOGLE = "google"
    METHOD_CHOICES = [
        (METHOD_PASSWORD, "Password"),
        (METHOD_GOOGLE, "Google"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="login_events",
    )
    timestamp = models.DateTimeField(auto_now_add=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(blank=True)
    method = models.CharField(max_length=20, choices=METHOD_CHOICES)
    success = models.BooleanField(default=False)
    failure_reason = models.TextField(blank=True)
    source = models.CharField(max_length=64, blank=True)

    class Meta:
        ordering = ["-timestamp"]
        indexes = [
            models.Index(fields=["user", "timestamp"]),
            models.Index(fields=["method", "success"]),
        ]

# ----------------------------
# Perfil da Empresa
# ----------------------------

class CompanyProfile(models.Model):
    STATUS_PENDING = "PENDING"
    STATUS_APPROVED = "APPROVED"
    STATUS_REJECTED = "REJECTED"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_APPROVED, "Approved"),
        (STATUS_REJECTED, "Rejected"),
    ]

    VALIDATION_TYPE_CHOICES = [
        ("manual", "Manual"),
        ("automatic", "Automática"),
    ]
    ACTIVATION_ONBOARDING = "onboarding_required"
    ACTIVATION_ACTIVE = "active"
    ACTIVATION_CHOICES = [
        (ACTIVATION_ONBOARDING, "Onboarding Required"),
        (ACTIVATION_ACTIVE, "Active"),
    ]
    ACCESS_MANAGED_BY_SCHOOL = "managed_by_school"
    ACCESS_ACTIVATION_PENDING = "activation_pending"
    ACCESS_ACTIVE_WITH_ACCOUNT = "active_with_account"
    ACCESS_DISABLED = "disabled"
    ACCESS_STATUS_CHOICES = [
        (ACCESS_MANAGED_BY_SCHOOL, "Managed by School"),
        (ACCESS_ACTIVATION_PENDING, "Activation Pending"),
        (ACCESS_ACTIVE_WITH_ACCOUNT, "Active With Account"),
        (ACCESS_DISABLED, "Disabled"),
    ]

    uuid = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="company_profile",
    )
    nif = models.CharField(max_length=9, unique=True)
    nome_empresa = models.CharField(max_length=255, blank=True)
    name = models.CharField(max_length=255, blank=True)
    trade_name = models.CharField(max_length=255, blank=True)
    email = models.EmailField(blank=True)
    legal_name = models.CharField(max_length=255, blank=True)
    company_email = models.EmailField(blank=True)
    phone = models.CharField(max_length=50, blank=True)
    mobile = models.CharField(max_length=50, blank=True)
    logo = models.FileField(
        upload_to=company_logo_upload_to,
        blank=True,
        null=True,
        validators=[FileExtensionValidator(ALLOWED_LOGO_EXTENSIONS)],
    )
    website = models.URLField(blank=True)
    address_line = models.CharField(max_length=255, blank=True)
    postal_code = models.CharField(max_length=20, blank=True)
    city = models.CharField(max_length=100, blank=True)
    description = models.TextField(blank=True)
    contact_name = models.CharField(max_length=255, blank=True)
    contact_role = models.CharField(max_length=255, blank=True)
    contact_email = models.EmailField(blank=True)
    contact_mobile = models.CharField(max_length=50, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    activation_status = models.CharField(
        max_length=32,
        choices=ACTIVATION_CHOICES,
        default=ACTIVATION_ONBOARDING,
    )
    access_status = models.CharField(
        max_length=32,
        choices=ACCESS_STATUS_CHOICES,
        default=ACCESS_ACTIVE_WITH_ACCOUNT,
        db_index=True,
    )
    managed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="managed_companies",
    )
    access_activated_at = models.DateTimeField(null=True, blank=True)
    profile_completed = models.BooleanField(default=False)
    onboarding_submitted_at = models.DateTimeField(null=True, blank=True)
    onboarding_submission_notified = models.BooleanField(default=False)
    pending_email_sent_at = models.DateTimeField(null=True, blank=True)
    onboarding_dc_emailed_at = models.DateTimeField(null=True, blank=True)
    activation_email_sent_at = models.DateTimeField(null=True, blank=True)
    approved_email_sent_at = models.DateTimeField(null=True, blank=True)
    rejected_email_sent_at = models.DateTimeField(null=True, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="approved_companies",
    )
    rejection_reason = models.TextField(blank=True, null=True)
    tipo_validacao = models.CharField(max_length=10, choices=VALIDATION_TYPE_CHOICES, default="manual")
    data_origin = models.JSONField(default=dict, blank=True)
    lookup_meta = models.JSONField(default=dict, blank=True)
    requested_course_ids = models.JSONField(default=list, blank=True)
    requested_areas = models.TextField(blank=True)
    uses_tutors = models.BooleanField(
        default=False,
        help_text=(
            "Opt-in flag: when True, this company delegates operational "
            "responsibility on each internship assignment to a per-assignment "
            "Company Tutor. Phase 1 introduces the flag and the supporting "
            "models without changing any runtime behavior."
        ),
    )
    created_at = models.DateTimeField(auto_now_add=True, null=True)
    updated_at = models.DateTimeField(auto_now=True, null=True)
    courses = models.ManyToManyField(
        "users.Course",
        through="users.CompanyCourse",
        related_name="companies",
        blank=True,
    )

    def __str__(self):
        display_name = self.legal_name or self.trade_name or self.nome_empresa or getattr(self.user, "email", "")
        return f"{display_name} ({self.nif})"

    def completion_state(self):
        from users.services.profile_completeness import get_missing_fields

        missing = get_missing_fields(self)
        return {"is_complete": len(missing) == 0, "missing_fields": missing}

    def get_missing_fields(self):
        return self.completion_state()["missing_fields"]

    def compute_profile_completed(self):
        return self.completion_state()["is_complete"]

    def save(self, *args, **kwargs):
        update_fields = kwargs.get("update_fields")
        if self.user_id and (
            self.access_status in {self.ACCESS_MANAGED_BY_SCHOOL, self.ACCESS_ACTIVATION_PENDING}
            or self.access_activated_at is None
        ):
            if self.access_status in {self.ACCESS_MANAGED_BY_SCHOOL, self.ACCESS_ACTIVATION_PENDING}:
                self.access_status = self.ACCESS_ACTIVE_WITH_ACCOUNT
            if self.access_activated_at is None:
                self.access_activated_at = timezone.now()
            if update_fields is not None:
                update_fields = set(update_fields)
                update_fields.update({"access_status", "access_activated_at"})
                kwargs["update_fields"] = list(update_fields)
        computed = self.compute_profile_completed()
        if self.profile_completed != computed:
            self.profile_completed = computed
            if update_fields is not None:
                update_fields = set(update_fields)
                update_fields.add("profile_completed")
                kwargs["update_fields"] = list(update_fields)
        super().save(*args, **kwargs)


class CompanyAccessActivationToken(models.Model):
    company = models.ForeignKey(
        "users.CompanyProfile",
        on_delete=models.CASCADE,
        related_name="access_activation_tokens",
    )
    token_hash = models.CharField(max_length=64, unique=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="company_access_activation_tokens_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["company", "created_at"]),
            models.Index(fields=["expires_at", "used_at"]),
        ]

    @staticmethod
    def hash_token(raw_token: str) -> str:
        salted = f"{raw_token}{settings.SECRET_KEY}"
        return hashlib.sha256(salted.encode("utf-8")).hexdigest()

    @classmethod
    def issue_for_company(cls, company, created_by=None, ttl=None):
        if ttl is None:
            ttl = getattr(settings, "COMPANY_ACCESS_ACTIVATION_TOKEN_TTL", timedelta(days=30))
        raw_token = secrets.token_urlsafe(32)
        token = cls.objects.create(
            company=company,
            token_hash=cls.hash_token(raw_token),
            created_by=created_by,
            expires_at=timezone.now() + ttl,
        )
        return raw_token, token

    def is_expired(self) -> bool:
        return self.expires_at <= timezone.now()


class CompanyCourse(models.Model):
    # Legacy global company-course relation kept temporarily during migration
    # to year-aware operational scope in CompanyCourseScope.
    company = models.ForeignKey(
        "users.CompanyProfile",
        on_delete=models.CASCADE,
        related_name="company_courses",
    )
    course = models.ForeignKey(
        "users.Course",
        on_delete=models.CASCADE,
        related_name="company_courses",
    )
    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["company", "course"], name="uniq_company_course"),
        ]
        indexes = [
            models.Index(fields=["company", "course"]),
            models.Index(fields=["course", "is_active"]),
        ]

    def __str__(self):
        return f"{self.company} -> {self.course}"


class CompanyCourseScope(models.Model):
    company = models.ForeignKey(
        "users.CompanyProfile",
        on_delete=models.CASCADE,
        related_name="company_course_scopes",
    )
    course = models.ForeignKey(
        "users.Course",
        on_delete=models.CASCADE,
        related_name="company_course_scopes",
    )
    school_year = models.ForeignKey(
        "users.SchoolYear",
        on_delete=models.PROTECT,
        related_name="company_course_scopes",
    )
    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["company", "course", "school_year"],
                name="uniq_company_course_scope_year",
            ),
        ]
        indexes = [
            models.Index(fields=["company", "school_year", "is_active"]),
            models.Index(fields=["course", "school_year", "is_active"]),
            models.Index(fields=["school_year", "is_active"]),
        ]

    def __str__(self):
        return f"{self.company} -> {self.course} [{self.school_year.code}]"


class CompanySchoolYearActivation(models.Model):
    company = models.ForeignKey(
        "users.CompanyProfile",
        on_delete=models.CASCADE,
        related_name="school_year_activations",
    )
    school_year = models.ForeignKey(
        "users.SchoolYear",
        on_delete=models.PROTECT,
        related_name="company_activations",
    )
    is_active = models.BooleanField(default=True)
    activated_at = models.DateTimeField(null=True, blank=True)
    activated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="company_school_year_activations",
    )
    activation_email_sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["company", "school_year"],
                name="uniq_company_school_year_activation",
            ),
        ]
        indexes = [
            models.Index(fields=["company", "school_year", "is_active"]),
            models.Index(fields=["school_year", "is_active"]),
        ]

    def __str__(self):
        state = "active" if self.is_active else "inactive"
        return f"{self.company} [{self.school_year.code}] {state}"


# ----------------------------
# Tutor da Empresa (Phase 1 — fundação técnica, sem comportamento operacional)
# ----------------------------

class CompanyLocation(models.Model):
    """Physical unit of a company (e.g. Empresa Exemplo / Unidade Local).

    Introduced in Phase 1 of the Company Tutor rollout. The model exists so
    assignments and tutors can reference a specific operational unit without
    altering existing flows. No runtime behavior depends on it yet.
    """

    company = models.ForeignKey(
        "users.CompanyProfile",
        on_delete=models.CASCADE,
        related_name="locations",
    )
    name = models.CharField(max_length=255)
    address_line = models.CharField(max_length=255, blank=True)
    postal_code = models.CharField(max_length=20, blank=True)
    city = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=50, blank=True)
    email = models.EmailField(blank=True)
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["company", "name"],
                name="uniq_company_location_name",
            ),
        ]
        indexes = [
            models.Index(fields=["company", "is_active"]),
        ]

    def __str__(self):
        return f"{self.company} :: {self.name}"


class CompanyTutor(models.Model):
    """Per-user record marking a User as a tutor of a specific company.

    Phase 1 introduces the model and FK relations. No endpoint reads or
    writes this model yet; ``CompanyProfile.uses_tutors`` remains False by
    default, and ``InternshipAssignment.company_tutor`` remains NULL on
    every existing row, so the runtime behavior is unchanged.

    The relation between this model and ``User.role`` is enforced at
    application level via ``clean()`` (and ``save()``). The FK chooser is
    further constrained to ``role="company_tutor"`` via ``limit_choices_to``
    so the Django admin does not present unrelated users.
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="company_tutor",
        limit_choices_to={"role": "company_tutor"},
    )
    company = models.ForeignKey(
        "users.CompanyProfile",
        on_delete=models.CASCADE,
        related_name="tutors",
    )
    default_location = models.ForeignKey(
        "users.CompanyLocation",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="default_for_tutors",
    )
    phone = models.CharField(max_length=50, blank=True)
    position = models.CharField(max_length=120, blank=True)
    is_active = models.BooleanField(default=True)
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="company_tutors_invited",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["company", "is_active"]),
        ]

    def __str__(self):
        state = "active" if self.is_active else "inactive"
        return f"Tutor {getattr(self.user, 'email', self.user_id)} -> {self.company} ({state})"

    def clean(self):
        super().clean()
        user_role = getattr(self.user, "role", None)
        if user_role != "company_tutor":
            raise ValidationError(
                {"user": "O utilizador associado a um CompanyTutor tem de ter role='company_tutor'."}
            )
        if self.default_location_id and self.default_location.company_id != self.company_id:
            raise ValidationError(
                {"default_location": "A unidade indicada não pertence a esta empresa."}
            )

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class CompanyCourseAssociationRequest(models.Model):
    """Tracks a pending request to associate an existing company to a course.

    The pending request is decoupled from the operational authorization
    (``CompanyCourseScope``). A Director of Course raises a request for a
    company×course×school_year; the Super Director approves or rejects it.
    Only after approval is the corresponding ``CompanyCourseScope`` activated
    and (if needed) the company itself moved to APPROVED + ACTIVE state.
    """

    STATUS_PENDING = "pending"
    STATUS_APPROVED = "approved"
    STATUS_REJECTED = "rejected"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_APPROVED, "Approved"),
        (STATUS_REJECTED, "Rejected"),
    ]

    company = models.ForeignKey(
        "users.CompanyProfile",
        on_delete=models.CASCADE,
        related_name="course_association_requests",
    )
    course = models.ForeignKey(
        "users.Course",
        on_delete=models.CASCADE,
        related_name="company_association_requests",
    )
    school_year = models.ForeignKey(
        "users.SchoolYear",
        on_delete=models.CASCADE,
        related_name="company_association_requests",
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="company_association_requests_made",
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="company_association_requests_reviewed",
    )
    status = models.CharField(
        max_length=16,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING,
        db_index=True,
    )
    note = models.TextField(blank=True)
    rejection_reason = models.TextField(blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["status", "school_year", "course"]),
            models.Index(fields=["company", "status"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "course", "school_year"],
                condition=models.Q(status="pending"),
                name="uniq_pending_company_course_association",
            ),
        ]

    def __str__(self):
        return f"AssocRequest({self.company_id}→course={self.course_id}, year={self.school_year_id}, {self.status})"


# ----------------------------
# Perfil do Aluno
# ----------------------------

class StudentInvitationData(models.Model):
    invitation = models.OneToOneField(
        'users.Invitation',
        on_delete=models.CASCADE,
        related_name='student_invitation_data'  # renomeado para evitar conflito
    )
    full_name = models.CharField(max_length=255)
    student_number = models.CharField(max_length=20)
    nif = models.CharField(max_length=20)

    def __str__(self):
        return f"{self.full_name} ({self.student_number})"

class StudentProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="student_profile")
    course = models.ForeignKey(
        "users.Course",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="students",
    )
    curso = models.CharField(max_length=255, blank=True)
    student_number = models.CharField(max_length=20, blank=True)
    ano = models.PositiveIntegerField(null=True, blank=True)
    telefone = models.CharField(max_length=15, blank=True)
    class_group = models.CharField(max_length=50, blank=True)
    school_year = models.CharField(max_length=20, blank=True)

    def __str__(self):
        return f"Perfil Aluno: {self.user.get_full_name()}"


class Turma(models.Model):
    # Permanent class identity inside a course. The same Turma may have one
    # ClassGroup occurrence per SchoolYear, typically progressing one
    # curricular year at a time. Identity is (course, code).
    course = models.ForeignKey(
        "users.Course",
        on_delete=models.CASCADE,
        related_name="turmas",
    )
    code = models.CharField(max_length=50)
    label = models.CharField(max_length=100, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["course__name", "code"]
        constraints = [
            models.UniqueConstraint(fields=["course", "code"], name="uniq_turma_course_code"),
        ]
        indexes = [
            models.Index(fields=["course", "is_active"]),
        ]

    def clean(self):
        self.code = (self.code or "").strip()
        if not self.code:
            raise ValidationError({"code": "Código da turma é obrigatório."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.label or self.code


class ClassGroup(models.Model):
    """Annual occurrence of a permanent ``Turma`` inside a course/year-of-schooling."""

    school_year = models.ForeignKey(
        "users.SchoolYear",
        on_delete=models.PROTECT,
        related_name="class_groups",
    )
    course = models.ForeignKey(
        "users.Course",
        on_delete=models.CASCADE,
        related_name="class_groups",
    )
    turma = models.ForeignKey(
        "users.Turma",
        on_delete=models.PROTECT,
        related_name="occurrences",
    )
    curricular_year = models.PositiveIntegerField()
    code = models.CharField(max_length=50)
    label = models.CharField(max_length=100, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["school_year__starts_on", "course__name", "curricular_year", "code"]
        constraints = [
            models.UniqueConstraint(
                fields=["school_year", "turma"],
                name="uniq_class_group_year_turma",
            ),
        ]
        indexes = [
            models.Index(fields=["school_year", "course", "curricular_year"]),
            models.Index(fields=["course", "curricular_year", "is_active"]),
            models.Index(fields=["turma", "school_year"]),
        ]

    def _normalize_input_code(self):
        # Legacy callers (tests, fixtures, external imports) may pass the
        # year-prefixed annual code (e.g. "2INFA" or "12INFA") even though the
        # permanent Turma should be identified only by the base code
        # ("INFA"). Strip the year prefix when it unambiguously matches this
        # row's curricular year. We accept both the internal SIGEE value and
        # the Portuguese secondary-school mapping (1->10, 2->11, 3->12).
        code = (self.code or "").strip()
        year = self.curricular_year
        if year and code:
            candidates = [str(year)]
            if 1 <= year <= 3:
                candidates.append(str(year + 9))
            for prefix in candidates:
                if (
                    code.startswith(prefix)
                    and len(code) > len(prefix)
                    and not code[len(prefix)].isdigit()
                ):
                    code = code[len(prefix):].lstrip(".-_ ")
                    break
        self.code = code

    def _autoresolve_turma(self):
        # Same course + same code = same permanent Turma. Auto-resolve so
        # legacy callers (admin forms, seeds, fixtures, factories) continue
        # to work without explicitly creating a Turma.
        self._normalize_input_code()
        if self.turma_id is None and self.course_id and self.code:
            turma, _ = Turma.objects.get_or_create(
                course_id=self.course_id,
                code=self.code,
                defaults={"label": self.label or self.code, "is_active": True},
            )
            self.turma = turma

    def _display_curricular_year(self):
        """Map the internal curricular year to the year used in displayed
        codes and labels. SIGEE stores 1/2/3 for the three-year professional
        cycle but Portuguese secondary schools name turmas with the external
        10.º/11.º/12.º convention. Other ranges are shown as-is."""
        year = self.curricular_year or 0
        if 1 <= year <= 3:
            return year + 9
        return year

    def _refresh_derived_identity(self):
        # The annual code/label are always derived from the permanent Turma
        # (the base) and the curricular year. The stored columns are kept as
        # a denormalized cache so callers that filter by `class_group__code`
        # or join via `StudentEnrollment.class_group` keep working.
        if self.turma_id and self.curricular_year:
            base_code = (self.turma.code or "").strip()
            base_label = (self.turma.label or base_code).strip()
            display_year = self._display_curricular_year()
            self.code = f"{display_year}{base_code}" if base_code else ""
            self.label = f"{display_year}.º {base_label}" if base_label else ""

    def clean(self):
        if self.curricular_year not in SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES:
            raise ValidationError({"curricular_year": "O âmbito SIGEE atual suporta apenas 1.º, 2.º e 3.º ano."})
        self._refresh_derived_identity()
        if not self.code:
            raise ValidationError({"code": "Turma base é obrigatória."})
        if self.turma_id and self.course_id and self.turma.course_id != self.course_id:
            raise ValidationError({"turma": "A turma base tem de pertencer ao mesmo curso."})

    def save(self, *args, **kwargs):
        self._autoresolve_turma()
        self._refresh_derived_identity()
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.label or f"{self.curricular_year}.º {self.code}"


class StudentEnrollment(models.Model):
    STATUS_ENROLLED = "enrolled"
    STATUS_SUSPENDED = "suspended"
    STATUS_COMPLETED = "completed"
    STATUS_RETAINED = "retained"
    STATUS_DROPPED_OUT = "dropped_out"
    STATUS_TRANSFERRED_OUT = "transferred_out"
    STATUS_NOT_ENROLLED_NEXT_YEAR = "not_enrolled_next_year"
    STATUS_CHOICES = [
        (STATUS_ENROLLED, "Enrolled"),
        (STATUS_SUSPENDED, "Suspended"),
        (STATUS_COMPLETED, "Completed"),
        (STATUS_RETAINED, "Retained"),
        (STATUS_DROPPED_OUT, "Dropped Out"),
        (STATUS_TRANSFERRED_OUT, "Transferred Out"),
        (STATUS_NOT_ENROLLED_NEXT_YEAR, "Not Enrolled Next Year"),
    ]

    student_profile = models.ForeignKey(
        "users.StudentProfile",
        on_delete=models.CASCADE,
        related_name="enrollments",
    )
    school_year = models.ForeignKey(
        "users.SchoolYear",
        on_delete=models.PROTECT,
        related_name="enrollments",
    )
    course = models.ForeignKey(
        "users.Course",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="enrollments",
    )
    class_group = models.CharField(max_length=50, blank=True)
    class_group_ref = models.ForeignKey(
        "users.ClassGroup",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="enrollments",
    )
    curricular_year = models.PositiveIntegerField(null=True, blank=True)
    required_total_minutes = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default=STATUS_ENROLLED)
    enrolled_at = models.DateTimeField(default=timezone.now)
    completed_at = models.DateTimeField(null=True, blank=True)
    dropped_out_at = models.DateTimeField(null=True, blank=True)
    dropout_reason = models.TextField(blank=True, null=True)
    previous_course = models.ForeignKey(
        "users.Course",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="enrollments_previous",
    )
    changed_course_at = models.DateTimeField(null=True, blank=True)
    changed_course_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="enrollment_course_changes",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["student_profile", "school_year"],
                name="uniq_student_enrollment_year",
            ),
        ]
        indexes = [
            models.Index(fields=["school_year", "status"], name="users_enrol_school__4b213f_idx"),
            models.Index(fields=["course", "school_year"], name="users_enrol_course__28e5a0_idx"),
            models.Index(fields=["class_group_ref", "status"]),
        ]

    def __str__(self):
        return f"{self.student_profile} @ {self.school_year.code}"

    def save(self, *args, **kwargs):
        if self.class_group_ref_id and not self.class_group:
            self.class_group = self.class_group_ref.code
        return super().save(*args, **kwargs)


class StudentEnrollmentTransitionDecision(models.Model):
    ACTION_PROGRESS = "progress"
    ACTION_RETAIN = "retain"
    ACTION_CHANGE_CLASS = "change_class"
    ACTION_COMPLETE = "complete"
    ACTION_TRANSFER_OUT = "transfer_out"
    ACTION_DO_NOT_ENROLL = "do_not_enroll"
    ACTION_CHOICES = [
        (ACTION_PROGRESS, "Progress"),
        (ACTION_RETAIN, "Retain"),
        (ACTION_CHANGE_CLASS, "Change class"),
        (ACTION_COMPLETE, "Complete"),
        (ACTION_TRANSFER_OUT, "Transfer out"),
        (ACTION_DO_NOT_ENROLL, "Do not enroll"),
    ]
    ACTIONS_REQUIRING_TARGET_ENROLLMENT = {ACTION_PROGRESS, ACTION_RETAIN, ACTION_CHANGE_CLASS}

    source_enrollment = models.ForeignKey(
        "users.StudentEnrollment",
        on_delete=models.PROTECT,
        related_name="transition_decisions_as_source",
    )
    target_enrollment = models.ForeignKey(
        "users.StudentEnrollment",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="transition_decisions_as_target",
    )
    source_school_year = models.ForeignKey(
        "users.SchoolYear",
        on_delete=models.PROTECT,
        related_name="transition_decisions_as_source",
    )
    target_school_year = models.ForeignKey(
        "users.SchoolYear",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="transition_decisions_as_target",
    )
    action = models.CharField(max_length=32, choices=ACTION_CHOICES)
    source_class_group = models.ForeignKey(
        "users.ClassGroup",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="transition_decisions_as_source",
    )
    target_class_group = models.ForeignKey(
        "users.ClassGroup",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="transition_decisions_as_target",
    )
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="transition_decisions",
    )
    decided_at = models.DateTimeField(default=timezone.now)
    note = models.TextField(blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-decided_at", "-id"]
        indexes = [
            models.Index(fields=["source_school_year", "action"]),
            models.Index(fields=["target_school_year", "action"]),
            models.Index(fields=["source_enrollment", "decided_at"]),
        ]

    def __str__(self):
        return f"{self.source_enrollment_id} -> {self.action}"


class StudentDetails(models.Model):
    profile = models.OneToOneField(
        'users.StudentProfile',
        on_delete=models.CASCADE,
        related_name='details'
    )
    full_name = models.CharField(max_length=255)
    student_number = models.CharField(max_length=20)
    nif = models.CharField(max_length=20)
    telefone = models.CharField(max_length=15, blank=True)
    morada = models.CharField(max_length=255, blank=True)
    curso = models.CharField(max_length=255, blank=True)

    def __str__(self):
        return f"Detalhes: {self.full_name} ({self.student_number})"



# ----------------------------
# Perfil do Diretor de Curso
# ----------------------------

class DirectorProfile(models.Model):
    # Legacy/additive director-side responsibility carrier. The presence of
    # this profile is evidence that the person may hold director
    # responsibility, but current runtime authorization still depends on
    # ``User.role`` until acting-context support lands.
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="director_profile")
    departamento = models.CharField(max_length=255, blank=True)
    is_active = models.BooleanField(default=True)
    deactivated_at = models.DateTimeField(null=True, blank=True)
    deactivated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="deactivated_director_profiles",
    )
    deactivation_reason = models.CharField(max_length=120, blank=True)
    deactivation_note = models.TextField(blank=True)
    courses = models.ManyToManyField(
        "users.Course",
        through="users.DirectorCourse",
        related_name="directors",
        blank=True,
    )
    onboarding_preferred_course = models.ForeignKey(
        "users.Course",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="director_onboarding_preferences",
    )
    onboarding_preferred_area_text = models.CharField(max_length=255, blank=True)
    onboarding_note = models.TextField(blank=True)
    onboarding_interest_submitted_at = models.DateTimeField(null=True, blank=True)
    onboarding_interest_notified_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"Perfil Diretor: {self.user.get_full_name()}"


class SchoolYear(models.Model):
    STATUS_PLANNED = "planned"
    STATUS_ACTIVE = "active"
    STATUS_CLOSED = "closed"
    STATUS_CHOICES = [
        (STATUS_PLANNED, "Planned"),
        (STATUS_ACTIVE, "Active"),
        (STATUS_CLOSED, "Closed"),
    ]

    code = models.CharField(max_length=20, unique=True)
    starts_on = models.DateField()
    ends_on = models.DateField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PLANNED)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-starts_on"]
        constraints = [
            models.UniqueConstraint(
                fields=["status"],
                condition=models.Q(status="active"),
                name="uniq_active_school_year",
            ),
        ]
        indexes = [
            models.Index(fields=["status"]),
            models.Index(fields=["starts_on", "ends_on"]),
        ]

    def __str__(self):
        return self.code

    def clean(self):
        if self.starts_on and self.ends_on and self.starts_on > self.ends_on:
            raise ValidationError({"ends_on": "End date must be after start date."})
        if self.status == self.STATUS_ACTIVE:
            conflict_qs = SchoolYear.objects.filter(status=self.STATUS_ACTIVE)
            if self.pk:
                conflict_qs = conflict_qs.exclude(pk=self.pk)
            if conflict_qs.exists():
                raise ValidationError({"status": "Only one school year can be active."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class CurricularYear(models.Model):
    """Configurable year-of-schooling reference.

    This is intentionally separate from ``SchoolYear``. ``value`` represents
    1st year, 2nd year, 9th year, etc.; it never represents an academic year
    such as 2025/2026.
    """

    value = models.PositiveIntegerField(unique=True)
    label = models.CharField(max_length=50)
    is_active = models.BooleanField(default=True)
    ordering = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["ordering", "value"]
        indexes = [
            models.Index(fields=["is_active", "ordering"]),
            models.Index(fields=["value"]),
        ]

    def __str__(self):
        return self.label or f"{self.value}.º ano"

    def clean(self):
        if self.is_active and self.value not in SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES:
            raise ValidationError({"is_active": "O âmbito SIGEE atual suporta apenas 1.º, 2.º e 3.º ano."})


class DirectorCourse(models.Model):
    # Director scope relation. This stores course scope for the director
    # responsibility; it is not itself the active acting context.
    director = models.ForeignKey(
        "users.DirectorProfile",
        on_delete=models.CASCADE,
        related_name="director_courses",
    )
    course = models.ForeignKey(
        "users.Course",
        on_delete=models.CASCADE,
        related_name="director_courses",
    )
    school_year = models.ForeignKey(
        "users.SchoolYear",
        on_delete=models.PROTECT,
        related_name="director_courses",
        null=True,
        blank=True,
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["director", "course", "school_year"], name="uniq_director_course_year"),
        ]
        indexes = [
            models.Index(fields=["director", "course"]),
            models.Index(fields=["course", "is_active"]),
            models.Index(fields=["school_year", "is_active"]),
        ]

    def __str__(self):
        suffix = f" [{self.school_year}]" if self.school_year else ""
        return f"{self.director} -> {self.course}{suffix}"


class OperationalGroup(models.Model):
    # Permanent coordination area for a Course. Supervisor/director
    # memberships on the same group define scoped responsibilities; the
    # annual dimension lives on ClassGroup and on the per-class director
    # assignment, not on the group itself.
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        indexes = [
            models.Index(fields=["is_active"]),
        ]

    def __str__(self):
        return self.name


class OperationalGroupMembership(models.Model):
    ROLE_SUPERVISOR = "supervisor"
    ROLE_DIRECTOR = "director"
    ROLE_CHOICES = [
        (ROLE_SUPERVISOR, "Supervisor"),
        (ROLE_DIRECTOR, "Director"),
    ]
    # Membership role describes scoped responsibility inside the operational
    # group. It is separate from the legacy singular runtime ``User.role``.

    group = models.ForeignKey(
        "users.OperationalGroup",
        on_delete=models.CASCADE,
        related_name="memberships",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="operational_group_memberships",
    )
    role_in_group = models.CharField(max_length=20, choices=ROLE_CHOICES)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["group", "user", "role_in_group"],
                name="uniq_operational_group_membership_role",
            ),
        ]
        indexes = [
            models.Index(fields=["user", "role_in_group"]),
            models.Index(fields=["group", "role_in_group"]),
        ]

    def __str__(self):
        return f"{self.user.email} -> {self.group} ({self.role_in_group})"


class OperationalGroupCourse(models.Model):
    group = models.ForeignKey(
        "users.OperationalGroup",
        on_delete=models.CASCADE,
        related_name="group_courses",
    )
    course = models.ForeignKey(
        "users.Course",
        on_delete=models.CASCADE,
        related_name="operational_group_courses",
    )
    curricular_years = models.ManyToManyField(
        "users.CurricularYear",
        blank=True,
        related_name="operational_group_courses",
        help_text=(
            "Anos de escolaridade abrangidos para este curso. Vazio significa todos os anos de escolaridade."
        ),
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["group", "course"], name="uniq_operational_group_course"),
        ]
        indexes = [
            models.Index(fields=["group", "course"]),
            models.Index(fields=["course"]),
        ]

    def __str__(self):
        return f"{self.group} -> {self.course}"


class OperationalGroupCourseDirectorAssignment(models.Model):
    STATUS_ACTIVE = "active"
    STATUS_TEMPORARILY_SUSPENDED = "temporarily_suspended"
    STATUS_REPLACED = "replaced"
    STATUS_ENDED = "ended"
    STATUS_CHOICES = [
        (STATUS_ACTIVE, "Ativo"),
        (STATUS_TEMPORARILY_SUSPENDED, "Suspenso temporariamente"),
        (STATUS_REPLACED, "Substituído"),
        (STATUS_ENDED, "Terminado"),
    ]

    group_course = models.ForeignKey(
        "users.OperationalGroupCourse",
        on_delete=models.CASCADE,
        related_name="director_assignments",
    )
    curricular_year = models.ForeignKey(
        "users.CurricularYear",
        on_delete=models.PROTECT,
        related_name="operational_group_director_assignments",
    )
    class_group = models.ForeignKey(
        "users.ClassGroup",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="director_assignments",
    )
    director = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="operational_group_course_year_assignments",
        limit_choices_to={"role": "director"},
    )
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default=STATUS_ACTIVE)
    is_active = models.BooleanField(default=True)
    requires_director_replacement = models.BooleanField(default=False)
    assigned_at = models.DateTimeField(default=timezone.now)
    ended_at = models.DateTimeField(null=True, blank=True)
    effective_from = models.DateField(null=True, blank=True)
    changed_at = models.DateTimeField(null=True, blank=True)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="changed_operational_director_assignments",
    )
    replacement_reason = models.CharField(max_length=100, blank=True)
    replacement_note = models.TextField(blank=True)
    end_reason = models.CharField(max_length=100, blank=True)
    end_note = models.TextField(blank=True)
    replaced_by = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="replaces",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["group_course", "curricular_year", "class_group", "director"],
                name="uniq_operational_course_year_director",
            ),
            models.UniqueConstraint(
                fields=["group_course", "curricular_year", "class_group"],
                condition=models.Q(status="active", is_active=True),
                name="uniq_active_director_per_class_group",
            ),
            # Active operational assignments MUST carry an explicit
            # ``class_group``. NULL is reserved for legacy/inactive rows
            # kept for audit history. A Super Director assigns each turma
            # manually — there is no implicit "all classes" mode.
            models.CheckConstraint(
                check=(
                    ~models.Q(is_active=True, status="active")
                    | models.Q(class_group__isnull=False)
                ),
                name="no_active_assignment_without_class_group",
            ),
        ]
        indexes = [
            models.Index(fields=["director", "is_active"]),
            models.Index(fields=["status", "is_active"]),
            models.Index(fields=["curricular_year", "is_active"]),
            models.Index(fields=["class_group", "is_active"]),
            models.Index(fields=["group_course", "curricular_year"]),
        ]

    def __str__(self):
        turma = f" | {self.class_group}" if self.class_group_id else ""
        return f"{self.group_course} | {self.curricular_year}{turma} -> {self.director.email}"


class TechnicianCourse(models.Model):
    technician = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="technician_courses",
        limit_choices_to={"role": "staff_technician"},
    )
    course = models.ForeignKey(
        "users.Course",
        on_delete=models.CASCADE,
        related_name="technician_courses",
    )
    school_year = models.ForeignKey(
        "users.SchoolYear",
        on_delete=models.PROTECT,
        related_name="technician_courses",
        null=True,
        blank=True,
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["technician", "course", "school_year"], name="uniq_technician_course_year"),
        ]
        indexes = [
            models.Index(fields=["technician", "course"]),
            models.Index(fields=["school_year", "is_active"]),
        ]

    def __str__(self):
        suffix = f" [{self.school_year}]" if self.school_year else ""
        return f"{self.technician} -> {self.course}{suffix}"


class Course(models.Model):
    name = models.CharField(max_length=255)
    code = models.CharField(max_length=20, blank=True)
    final_curricular_year = models.PositiveSmallIntegerField(default=3)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        indexes = [
            models.Index(fields=["active", "name"]),
            models.Index(fields=["code"]),
        ]

    def __str__(self):
        return f"{self.name} ({self.code})" if self.code else self.name


class DomainEvent(models.Model):
    event_type = models.CharField(max_length=100, db_index=True)
    occurred_at = models.DateTimeField(auto_now_add=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="domain_events",
    )
    scope_school_year = models.ForeignKey(
        "users.SchoolYear",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="domain_events",
    )
    scope_course = models.ForeignKey(
        "users.Course",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="domain_events",
    )
    entity_type = models.CharField(max_length=100)
    entity_id = models.CharField(max_length=100)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-occurred_at"]
        indexes = [
            models.Index(fields=["event_type", "occurred_at"]),
            models.Index(fields=["scope_school_year", "occurred_at"]),
            models.Index(fields=["entity_type", "entity_id"]),
        ]

    def __str__(self):
        return f"{self.event_type} ({self.entity_type}:{self.entity_id})"


class InstitutionProfile(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    institution_name = models.CharField(max_length=255, blank=True)
    short_name = models.CharField(max_length=64, blank=True, default="")
    platform_name = models.CharField(max_length=255, blank=True, default="")
    country = models.CharField(max_length=8, blank=True, default="")
    language = models.CharField(max_length=16, blank=True, default="")
    timezone = models.CharField(max_length=64, blank=True, default="")
    public_domain = models.CharField(max_length=255, blank=True, default="")
    phone = models.CharField(max_length=30, blank=True)
    institutional_email = models.EmailField(blank=True)
    support_email = models.EmailField(blank=True, default="")
    address = models.CharField(max_length=255, blank=True)
    logo_url = models.URLField(blank=True)
    primary_color = models.CharField(max_length=32, blank=True, default="")
    secondary_color = models.CharField(max_length=32, blank=True, default="")
    website = models.URLField(blank=True)
    privacy_policy_url = models.URLField(blank=True, default="")
    terms_url = models.URLField(blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Perfil institucional"
        verbose_name_plural = "Perfil institucional"

    def __str__(self):
        return self.institution_name or "Perfil institucional"

    @classmethod
    def get_solo(cls):
        obj, _created = cls.objects.get_or_create(pk=1)
        return obj


class Notification(models.Model):
    TYPE_MISSING_DAILY_LOGS = NotificationType.MISSING_DAILY_LOGS
    TYPE_PENDING_DAILY_LOG_REVIEW = NotificationType.PENDING_DAILY_LOG_REVIEW
    TYPE_PENDING_EXCEPTION = NotificationType.PENDING_EXCEPTION
    TYPE_REQUIRED_DOCUMENT_MISSING = NotificationType.REQUIRED_DOCUMENT_MISSING
    TYPE_READY_TO_COMPLETE = NotificationType.READY_TO_COMPLETE
    TYPE_CHOICES = [
        (TYPE_MISSING_DAILY_LOGS, "Missing daily logs"),
        (TYPE_PENDING_DAILY_LOG_REVIEW, "Pending daily log review"),
        (TYPE_PENDING_EXCEPTION, "Pending exception"),
        (TYPE_REQUIRED_DOCUMENT_MISSING, "Required document missing"),
        (TYPE_READY_TO_COMPLETE, "Ready to complete"),
    ]

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    type = models.CharField(max_length=100, db_index=True)
    title = models.CharField(max_length=255)
    message = models.TextField()
    link = models.CharField(max_length=255, blank=True, default="")
    metadata = models.JSONField(default=dict, blank=True)
    is_read = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(default=timezone.now)
    read_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["recipient", "is_read", "created_at"]),
            models.Index(fields=["recipient", "created_at"]),
            models.Index(fields=["type", "created_at"]),
            models.Index(fields=["recipient", "link", "type", "is_read"]),
            models.Index(fields=["recipient", "deleted_at", "created_at"]),
        ]

    def __str__(self):
        return f"{self.recipient_id}:{self.type}:{self.title}"
