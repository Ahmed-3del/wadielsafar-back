import uuid
from pathlib import Path

from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver

from apps.inquiries.storage import private_storage
from common.utilities import TimeStampedModel


class AttachmentKindChoices(models.TextChoices):
    """The documents a request form can ask for. The upload field for each is
    named `attachment_<value>`, so adding a kind here is all a new form needs
    on this side."""

    PERSONAL_PHOTO = "personal_photo", "Personal photo"
    DRIVING_LICENCE = "driving_licence", "Driving licence"
    PASSPORT = "passport", "Passport"


class ExtractionStatusChoices(models.TextChoices):
    """How far reading the text off a document has got. Blank for documents
    that are not read at all (only passports are, for now)."""

    NONE = "", "Not read"
    PENDING = "pending", "Pending"
    DONE = "done", "Done"
    NOT_FOUND = "not_found", "Text not found"
    FAILED = "failed", "Failed"


def attachment_path(instance: "InquiryAttachment", filename: str) -> str:
    # A random name, not the customer's: theirs can be anything, including a
    # path, and the stored name is never shown. The original is kept on the
    # row for the download's filename.
    return f"inquiries/{instance.inquiry_id}/{uuid.uuid4().hex}{Path(filename).suffix.lower()}"


class InquiryAttachment(TimeStampedModel):
    inquiry = models.ForeignKey(
        "inquiries.Inquiry", on_delete=models.CASCADE, related_name="attachments"
    )
    kind = models.CharField(max_length=30, choices=AttachmentKindChoices.choices)
    file = models.FileField(upload_to=attachment_path, storage=private_storage, max_length=255)
    original_name = models.CharField(max_length=255)
    # Checked against the file's own first bytes on the way in, so the
    # download can send it with this type rather than guess.
    content_type = models.CharField(max_length=100)
    size = models.PositiveIntegerField()
    # The text read off the document on our server (passports: the MRZ fields;
    # see services/passport_reader.py). Read after the request is saved, so it
    # starts pending.
    extraction_status = models.CharField(
        max_length=20, choices=ExtractionStatusChoices.choices, blank=True, default=""
    )
    extracted_data = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ("id",)
        constraints = [
            models.UniqueConstraint(
                fields=("inquiry", "kind"), name="unique_attachment_kind_per_inquiry"
            )
        ]

    def __str__(self):
        return f"{self.get_kind_display()} for inquiry {self.inquiry_id}"


@receiver(post_delete, sender=InquiryAttachment)
def _delete_stored_file(sender, instance, **kwargs):
    # A deleted row must not leave its passport scan on disk. post_delete
    # rather than delete(), because the cascade from an inquiry does not call
    # delete() on each attachment.
    if instance.file:
        instance.file.delete(save=False)
