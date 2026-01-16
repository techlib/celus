from api.models import OrganizationAPIKey
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .tasks import sync_key_prefixes_with_all_knowledgebases_task


@receiver(post_save, sender=OrganizationAPIKey)
def sync_new_prefix_with_knowledgebase(
    sender, instance, created, raw, using, update_fields, **kwargs
):
    sync_key_prefixes_with_all_knowledgebases_task()


@receiver(post_delete, sender=OrganizationAPIKey)
def sync_prefixes_with_knowledgebase_after_key_removal(sender, instance, using, **kwargs):
    sync_key_prefixes_with_all_knowledgebases_task()
