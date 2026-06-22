from django.core import mail
from django.test import override_settings

from users.utils.send_company_password_reset_email import send_company_password_reset_email
from users.utils.send_company_status_email import send_company_activated_email, send_company_approved_email
from users.utils.send_invitation_email import send_invitation_email


@override_settings(
    FRONTEND_BASE_URL="http://localhost:5173",
)
def test_invitation_email_is_multipart_with_html():
    mail.outbox.clear()
    send_invitation_email("invite@example.com", "abc123", "company")

    assert len(mail.outbox) == 1
    message = mail.outbox[0]
    assert message.alternatives
    html_body, content_type = message.alternatives[0]
    assert content_type == "text/html"
    assert "Plataforma de Estágios" in html_body
    assert "Aceitar Convite" in html_body
    assert "http://localhost:5173/company/invite/abc123" in html_body


@override_settings(FRONTEND_BASE_URL="http://localhost:5173")
def test_password_reset_email_has_html_and_ampersand_link():
    mail.outbox.clear()
    send_company_password_reset_email("co@example.com", "uid123", "tok456")

    assert len(mail.outbox) == 1
    message = mail.outbox[0]
    assert message.alternatives
    html_body, content_type = message.alternatives[0]
    assert content_type == "text/html"
    assert "http://localhost:5173/company/reset-password?uid=uid123&token=tok456" in html_body
    assert "&amp;token=" not in html_body


@override_settings(FRONTEND_BASE_URL="http://localhost:5173")
def test_company_approved_email_has_dashboard_link():
    mail.outbox.clear()
    send_company_approved_email("co@example.com", "ACME")

    assert len(mail.outbox) == 1
    message = mail.outbox[0]
    html_body, _content_type = message.alternatives[0]
    assert "http://localhost:5173/company/dashboard" in html_body


@override_settings(FRONTEND_BASE_URL="http://localhost:5173")
def test_company_activated_email_has_dashboard_link():
    mail.outbox.clear()
    send_company_activated_email("co@example.com", "ACME")

    assert len(mail.outbox) == 1
    message = mail.outbox[0]
    html_body, _content_type = message.alternatives[0]
    assert "http://localhost:5173/company/dashboard" in html_body
