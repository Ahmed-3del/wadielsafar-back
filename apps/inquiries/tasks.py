import logging

from celery import shared_task

from apps.inquiries.models import InquiryAttachment
from apps.inquiries.services.passport_reader import read_passport

logger = logging.getLogger(__name__)


@shared_task
def read_passport_attachment(attachment_id: int):
    """Read the text of a passport a customer attached. No retries: a photo
    that cannot be read now will not read better in a minute, and staff can
    ask again from the panel."""
    attachment = InquiryAttachment.objects.filter(pk=attachment_id).first()
    if attachment is None:
        logger.warning("Passport reading skipped: attachment %s no longer exists.", attachment_id)
        return None
    read_passport(attachment)
    return attachment.extraction_status
