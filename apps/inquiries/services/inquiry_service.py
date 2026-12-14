import logging

from django.db import transaction

from apps.inquiries.models import (
    AttachmentKindChoices,
    ExtractionStatusChoices,
    Inquiry,
    InquiryAttachment,
)
from apps.inquiries.services.passport_reader import enqueue_passport_reading
from apps.inquiries.storage import private_storage
from apps.integrations.zoho.tasks import sync_inquiry_to_zoho

logger = logging.getLogger(__name__)


class InquiryService:
    @staticmethod
    def create_inquiry(data: dict) -> Inquiry:
        """Save an enquiry with any documents sent along with it.

        All or nothing: an enquiry whose passport scan failed to save would
        reach an agent looking complete. `attachments` is the list
        InquiryCreateSerializer.validate builds.
        """
        data = dict(data)
        attachments = data.pop("attachments", None) or []
        stored = []
        to_read = []
        try:
            with transaction.atomic():
                inquiry = Inquiry.objects.create(**data)
                for item in attachments:
                    upload = item["file"]
                    attachment = InquiryAttachment(
                        inquiry=inquiry,
                        kind=item["kind"],
                        original_name=(upload.name or "")[-255:],
                        content_type=item["content_type"],
                        size=upload.size,
                    )
                    if attachment.kind == AttachmentKindChoices.PASSPORT:
                        attachment.extraction_status = ExtractionStatusChoices.PENDING
                        to_read.append(attachment)
                    attachment.file.save(upload.name, upload, save=False)
                    stored.append(attachment.file.name)
                    attachment.save()
        except Exception:
            # The rollback takes the rows back but not the files already
            # written; left behind, they would be passports nobody can find.
            for name in stored:
                private_storage.delete(name)
            raise
        InquiryService._enqueue_zoho_sync(inquiry)
        # On commit, so the worker never looks for a row it cannot see yet.
        # Outside a transaction that is straight away.
        for attachment in to_read:
            transaction.on_commit(
                lambda attachment=attachment: enqueue_passport_reading(attachment)
            )
        return inquiry

    @staticmethod
    def update_status(inquiry: Inquiry, status: str) -> Inquiry:
        inquiry.status = status
        inquiry.save(update_fields=["status", "updated_at"])
        return inquiry

    @staticmethod
    def _enqueue_zoho_sync(inquiry: Inquiry) -> None:
        try:
            sync_inquiry_to_zoho.delay(inquiry.pk)
        except Exception:
            # An unreachable broker must not turn a captured lead into a 500.
            # The inquiry row is saved either way and can be re-synced later.
            logger.exception("Could not enqueue the Zoho sync for inquiry %s", inquiry.pk)
