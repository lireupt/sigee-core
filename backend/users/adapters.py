from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from django.core.exceptions import PermissionDenied
from django.utils import timezone
from users.models import Invitation


class InvitationRequiredAdapter(DefaultSocialAccountAdapter):
    """
    Blocks social login unless there is a pending invitation for the user's email.
    Requires the invitation token to be in session (set via the invite link).
    """

    def pre_social_login(self, request, sociallogin):
        email = (sociallogin.user.email or "").lower()
        token = request.session.get("invitation_token")

        if not token or not email:
            raise PermissionDenied("Convite obrigatório para login.")

        now = timezone.now()
        invitation = Invitation.objects.filter(
            token_hash=Invitation.hash_token(token),
            email__iexact=email,
            accepted=False,
            revoked_at__isnull=True,
            expires_at__gt=now,
        ).first()

        if not invitation:
            raise PermissionDenied("Convite obrigatório para login.")

        # keep token in session for post-auth processing (profiles)
        request.session["invitation_token"] = str(invitation.token)
