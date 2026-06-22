from django.db import migrations, models
import hashlib


def backfill_invitation_token_hash(apps, schema_editor):
    Invitation = apps.get_model("users", "Invitation")
    for invitation in Invitation.objects.filter(token_hash__isnull=True):
        if invitation.token:
            invitation.token_hash = hashlib.sha256(str(invitation.token).encode("utf-8")).hexdigest()
            invitation.save(update_fields=["token_hash"])


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0029_rename_users_invite_em_st_idx_users_invit_email_72cf6f_idx_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="invitation",
            name="token_hash",
            field=models.CharField(blank=True, db_index=True, max_length=64, null=True, unique=True),
        ),
        migrations.RunPython(backfill_invitation_token_hash, migrations.RunPython.noop),
    ]
