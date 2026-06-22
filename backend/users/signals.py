from django.db.models.signals import pre_save, post_save
from django.dispatch import receiver

from users.models import CompanyProfile


@receiver(pre_save, sender=CompanyProfile)
def company_profile_pre_save(sender, instance, **kwargs):
    return


@receiver(post_save, sender=CompanyProfile)
def company_profile_post_save(sender, instance, created, **kwargs):
    return
