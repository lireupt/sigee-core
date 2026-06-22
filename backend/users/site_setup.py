from django.conf import settings
from django.contrib.sites.models import Site
from django.db.models.signals import post_migrate
from django.dispatch import receiver


@receiver(post_migrate)
def ensure_default_site(sender, **kwargs):
    """
    Guarantee that a Site object exists for SITE_ID so allauth can resolve providers.
    Uses env DJANGO_SITE_DOMAIN/DJANGO_SITE_NAME or falls back to ALLOWED_HOSTS/local defaults.
    """
    site_id = getattr(settings, "SITE_ID", 1)
    domain = getattr(settings, "SITE_DOMAIN", None)
    name = getattr(settings, "SITE_NAME", None)

    if not domain:
        # Prefer first allowed host if set, else localhost
        domain = settings.ALLOWED_HOSTS[0] if settings.ALLOWED_HOSTS else "localhost:8000"
    if not name:
        name = domain

    Site.objects.update_or_create(
        id=site_id,
        defaults={"domain": domain, "name": name},
    )
