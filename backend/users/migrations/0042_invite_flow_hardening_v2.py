import logging

from django.db import migrations, models
from django.db.models import Q
import django.db.models.deletion
from django.db.models.functions import Coalesce
from django.utils import timezone


logger = logging.getLogger(__name__)


def _normalize_target_role(role: str, target_role: str) -> str:
    target = (target_role or "").strip()
    if target:
        return target
    return "course_director" if role == "director" else role


def backfill_invite_scope_and_cleanup(apps, schema_editor):
    Invite = apps.get_model("users", "Invite")
    now = timezone.now()

    for invite in Invite.objects.all().iterator():
        updates = []
        normalized_email = (invite.email or "").strip().lower()
        if invite.email != normalized_email:
            invite.email = normalized_email
            updates.append("email")
        if invite.email_normalized != normalized_email:
            invite.email_normalized = normalized_email
            updates.append("email_normalized")

        normalized_target = _normalize_target_role(invite.role, invite.target_role)
        if invite.target_role != normalized_target:
            invite.target_role = normalized_target
            updates.append("target_role")

        scope_school_year = ""
        scope_course_id = None
        meta = invite.meta or {}
        if normalized_target == "student":
            scope_school_year = (meta.get("school_year") or "").strip()
            raw_course_id = str(meta.get("course_id") or "").strip()
            if raw_course_id.isdigit():
                scope_course_id = int(raw_course_id)

        if invite.scope_school_year != scope_school_year:
            invite.scope_school_year = scope_school_year
            updates.append("scope_school_year")
        if invite.scope_course_id != scope_course_id:
            invite.scope_course_id = scope_course_id
            updates.append("scope_course_id")

        if invite.resend_count is None:
            invite.resend_count = 0
            updates.append("resend_count")

        if updates:
            invite.save(update_fields=updates)

    seen = {}
    duplicate_ids = []
    active_qs = Invite.objects.filter(status="pending").order_by(
        "email_normalized",
        "target_role",
        "scope_course_id",
        "scope_school_year",
        "-created_at",
    )
    for invite in active_qs.iterator():
        key = (
            invite.email_normalized,
            invite.target_role,
            invite.scope_course_id,
            invite.scope_school_year,
        )
        if key in seen:
            duplicate_ids.append(invite.id)
            logger.info(
                "invite_active_duplicate_cleanup",
                extra={
                    "event": "invite_active_duplicate_cleanup",
                    "kept_invite_id": str(seen[key]),
                    "revoked_invite_id": str(invite.id),
                    "email": invite.email_normalized,
                    "target_role": invite.target_role,
                    "scope_course_id": invite.scope_course_id,
                    "scope_school_year": invite.scope_school_year,
                },
            )
        else:
            seen[key] = invite.id

    if duplicate_ids:
        Invite.objects.filter(id__in=duplicate_ids).update(
            status="revoked",
            error_reason="Auto-revoked during invite deduplication migration.",
            accepted_at=None,
        )
        logger.info(
            "invite_active_duplicate_cleanup_summary",
            extra={
                "event": "invite_active_duplicate_cleanup_summary",
                "revoked_count": len(duplicate_ids),
                "at": now.isoformat(),
            },
        )


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0041_rename_users_direc_school__93024d_idx_users_direc_school__f52440_idx_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="invite",
            name="accepted_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="invites_accepted",
                to="users.user",
            ),
        ),
        migrations.AddField(
            model_name="invite",
            name="email_normalized",
            field=models.CharField(blank=True, db_index=True, max_length=254),
        ),
        migrations.AddField(
            model_name="invite",
            name="resend_count",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="invite",
            name="scope_course",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="invite_scope_courses",
                to="users.course",
            ),
        ),
        migrations.AddField(
            model_name="invite",
            name="scope_school_year",
            field=models.CharField(blank=True, default="", max_length=20),
        ),
        migrations.RunPython(backfill_invite_scope_and_cleanup, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="invite",
            name="target_role",
            field=models.CharField(
                blank=True,
                choices=[
                    ("student", "Student"),
                    ("course_director", "Course Director"),
                    ("staff_technician", "Staff Technician"),
                ],
                default="",
                max_length=20,
            ),
        ),
        migrations.AddIndex(
            model_name="invite",
            index=models.Index(fields=["status"], name="users_invit_status_990761_idx"),
        ),
        migrations.AddIndex(
            model_name="invite",
            index=models.Index(
                fields=["scope_course", "scope_school_year"],
                name="users_invit_scope_c_84a2e6_idx",
            ),
        ),
        migrations.AddConstraint(
            model_name="invite",
            constraint=models.UniqueConstraint(
                models.F("email_normalized"),
                models.F("target_role"),
                Coalesce(models.F("scope_course_id"), models.Value(0)),
                models.F("scope_school_year"),
                condition=Q(status="pending"),
                name="uniq_active_invite_scope_v2",
            ),
        ),
    ]
