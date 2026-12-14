from pathlib import Path

from rest_framework import serializers

from apps.inquiries.models import InquiryAttachment

# A phone photo of a document is 2-6 MB; a scanned PDF less. Ten is room for
# the largest of those without letting one request fill the disk.
MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024

# What each accepted type starts with, and the extensions it may carry. The
# extension alone is the visitor's claim; the first bytes are what the file
# is. Both have to agree before anything is stored. No HEIC: staff open these
# on ordinary office machines, and the website asks the phone for JPEG.
_SIGNATURES = {
    "image/jpeg": ((".jpg", ".jpeg"), lambda head: head.startswith(b"\xff\xd8\xff")),
    "image/png": ((".png",), lambda head: head.startswith(b"\x89PNG\r\n\x1a\n")),
    "image/webp": ((".webp",), lambda head: head[:4] == b"RIFF" and head[8:12] == b"WEBP"),
    "application/pdf": ((".pdf",), lambda head: head.startswith(b"%PDF-")),
}

ALLOWED_EXTENSIONS = tuple(ext for exts, _ in _SIGNATURES.values() for ext in exts)


def sniff_content_type(upload) -> str | None:
    """The accepted type the upload's name and first bytes agree on, if any."""
    suffix = Path(upload.name or "").suffix.lower()
    upload.seek(0)
    head = upload.read(12)
    upload.seek(0)
    for content_type, (extensions, matches) in _SIGNATURES.items():
        if suffix in extensions and matches(head):
            return content_type
    return None


class AttachmentUploadField(serializers.FileField):
    """One document sent with an enquiry. Validated to a (file, content type)
    pair, so what is stored is exactly what was checked."""

    def to_internal_value(self, data):
        upload = super().to_internal_value(data)
        if upload.size > MAX_ATTACHMENT_BYTES:
            raise serializers.ValidationError(
                f"File is too large. The limit is {MAX_ATTACHMENT_BYTES // (1024 * 1024)} MB."
            )
        content_type = sniff_content_type(upload)
        if content_type is None:
            raise serializers.ValidationError(
                "Unsupported file. Send a JPG, PNG or WEBP photo, or a PDF."
            )
        return upload, content_type


class InquiryAttachmentSerializer(serializers.ModelSerializer):
    """What the panel lists. Deliberately no file URL: the file is fetched
    from the staff-only download endpoint by id."""

    # What was read off a passport is for staff. The website's own copy of a
    # new inquiry leaves it out, whether or not the reading has finished.
    STAFF_ONLY_FIELDS = ("extraction_status", "extracted_data")

    class Meta:
        model = InquiryAttachment
        fields = (
            "id",
            "kind",
            "original_name",
            "content_type",
            "size",
            "extraction_status",
            "extracted_data",
            "created_at",
        )
        read_only_fields = fields

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if self.context.get("public"):
            for name in self.STAFF_ONLY_FIELDS:
                data.pop(name, None)
        return data
