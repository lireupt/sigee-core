from django.contrib.sessions.middleware import SessionMiddleware
from django.test import RequestFactory
import pytest
from users.adapters import InvitationRequiredAdapter
from users.models import Invitation
from allauth.socialaccount.models import SocialLogin
from allauth.account.models import EmailAddress
from allauth.core.exceptions import ImmediateHttpResponse
from django.core.exceptions import PermissionDenied


def _request_with_session(factory):
    request = factory.get("/")
    middleware = SessionMiddleware(lambda req: None)
    middleware.process_request(request)
    request.session.save()
    return request


def _make_social_login(email):
    email_address = EmailAddress(email=email, verified=True, primary=True)
    login = SocialLogin(user=None)
    login.email_addresses = [email_address]
    # allauth populates user lazily; for this adapter we only need email on sociallogin.user
    login.user = type("obj", (), {"email": email})()
    return login


@pytest.mark.django_db
class TestInvitationRequiredAdapter:
    def setup_method(self):
        self.adapter = InvitationRequiredAdapter()
        self.factory = RequestFactory()

    def test_missing_token_denied(self):
        request = _request_with_session(self.factory)
        sociallogin = _make_social_login("user@escola.example")
        with pytest.raises(PermissionDenied):
            self.adapter.pre_social_login(request, sociallogin)

    def test_invitation_present_allows(self):
        inv = Invitation.objects.create(email="user@escola.example", role="student")
        request = _request_with_session(self.factory)
        request.session["invitation_token"] = str(inv.token)
        sociallogin = _make_social_login("user@escola.example")
        # Should not raise
        self.adapter.pre_social_login(request, sociallogin)
        assert request.session.get("invitation_token") == str(inv.token)

    def test_wrong_invitation_denied(self):
        Invitation.objects.create(email="other@escola.example", role="student")
        request = _request_with_session(self.factory)
        request.session["invitation_token"] = "00000000-0000-0000-0000-000000000000"
        sociallogin = _make_social_login("user@escola.example")
        with pytest.raises(PermissionDenied):
            self.adapter.pre_social_login(request, sociallogin)
