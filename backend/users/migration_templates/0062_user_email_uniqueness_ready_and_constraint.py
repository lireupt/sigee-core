from django.db import migrations, models
from django.db.models import Count, Q
from django.db.models.functions import Lower, Trim


def assert_user_email_uniqueness_ready(apps, schema_editor):
    """Refuse the migration when duplicate normalized emails still exist.

    Promotion note:
    - this file is intentionally stored outside the active migrations package
      until operators complete the duplicate cleanup rollout
    - move it into ``users/migrations/`` only after
      ``check_user_email_uniqueness_ready`` passes in the target environment
    """

    User = apps.get_model("users", "User")
    duplicates = list(
        User.objects.annotate(email_normalized=Lower(Trim("email")))
        .exclude(email_normalized="")
        .values("email_normalized")
        .annotate(total=Count("id"))
        .filter(total__gt=1)
        .order_by("email_normalized")
    )
    if duplicates:
        preview = ", ".join(f"{row['email_normalized']} ({row['total']})" for row in duplicates[:5])
        raise RuntimeError(
            "Cannot apply user email uniqueness migration while duplicate normalized "
            f"emails still exist: {preview}"
        )


def normalize_user_emails(apps, schema_editor):
    User = apps.get_model("users", "User")
    for user in User.objects.exclude(email="").iterator():
        normalized = (user.email or "").strip().lower()
        if user.email != normalized:
            user.email = normalized
            user.save(update_fields=["email"])


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0061_companyprofile_requested_preferences"),
    ]

    operations = [
        migrations.RunPython(assert_user_email_uniqueness_ready, migrations.RunPython.noop),
        migrations.RunPython(normalize_user_emails, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name="user",
            constraint=models.UniqueConstraint(
                Lower("email"),
                condition=~Q(email=""),
                name="uniq_users_email_ci_nonempty",
            ),
        ),
    ]
