from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0019_password_reset_token"),
    ]

    operations = [
        migrations.CreateModel(
            name="PasswordResetAudit",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("request_ip", models.GenericIPAddressField(blank=True, null=True)),
                ("source", models.CharField(max_length=64)),
                (
                    "triggered_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="password_reset_actions",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="password_reset_audits",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": ["-created_at"],
            },
        ),
        migrations.CreateModel(
            name="LoginEvent",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("timestamp", models.DateTimeField(auto_now_add=True)),
                ("ip_address", models.GenericIPAddressField(blank=True, null=True)),
                ("user_agent", models.TextField(blank=True)),
                ("method", models.CharField(choices=[("password", "Password"), ("google", "Google")], max_length=20)),
                ("success", models.BooleanField(default=False)),
                ("failure_reason", models.TextField(blank=True)),
                ("source", models.CharField(blank=True, max_length=64)),
                (
                    "user",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="login_events",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": ["-timestamp"],
            },
        ),
        migrations.AddIndex(
            model_name="passwordresetaudit",
            index=models.Index(fields=["user", "created_at"], name="users_passw_user_id_c0c7f1_idx"),
        ),
        migrations.AddIndex(
            model_name="passwordresetaudit",
            index=models.Index(fields=["source"], name="users_passw_source_6c9c31_idx"),
        ),
        migrations.AddIndex(
            model_name="loginevent",
            index=models.Index(fields=["user", "timestamp"], name="users_logi_user_id_29ce0a_idx"),
        ),
        migrations.AddIndex(
            model_name="loginevent",
            index=models.Index(fields=["method", "success"], name="users_logi_method_6e58d5_idx"),
        ),
    ]

