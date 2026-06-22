from rest_framework.response import Response
from rest_framework.views import APIView

from core.institution.auth import get_allowed_email_domains, get_auth_provider
from core.institution.config import get_effective_institution_config, get_institution_branding
from core.institution.features import feature_enabled


class PublicInstitutionConfigView(APIView):
    authentication_classes = []
    permission_classes = []

    def get(self, _request):
        config = get_effective_institution_config()
        branding = get_institution_branding()

        return Response(
            {
                "product_name": config.product_name,
                "platform_name": config.platform_name,
                "institution_name": config.institution_name,
                "institution_short_name": config.institution_short_name,
                "country": config.country,
                "language": config.language,
                "timezone": config.timezone,
                "public_domain": config.public_domain,
                "support_email": config.support_email,
                "privacy_policy_url": config.privacy_policy_url,
                "terms_url": config.terms_url,
                "auth_provider": get_auth_provider(),
                "allowed_email_domains": get_allowed_email_domains(),
                "student_email_preview_template": config.student_email_template,
                "features": {
                    "super_director": feature_enabled("SUPER_DIRECTOR"),
                    "company_tutor_workflow": feature_enabled("COMPANY_TUTOR_WORKFLOW"),
                    "daily_log_validation": feature_enabled("DAILY_LOG_VALIDATION"),
                    "retroactive_correction": feature_enabled("RETROACTIVE_CORRECTION"),
                },
                "branding": {
                    "logo_url": branding.logo_url,
                    "primary_color": branding.primary_color,
                    "secondary_color": branding.secondary_color,
                    "website_url": branding.website_url,
                },
            }
        )
