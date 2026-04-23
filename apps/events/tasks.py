import logging

from core.task_decorators import celus_task

from events.models import UserEvent

logger = logging.getLogger(__name__)


@celus_task
def send_unsent_event_emails_task():
    """
    Send emails for all unsent events.
    """
    logger.debug("Sent %d emails", UserEvent.objects.send_emails())
