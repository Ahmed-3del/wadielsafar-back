import json
from pathlib import Path
from unittest.mock import patch

import pytest
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from apps.inquiries.models import Inquiry, InquiryAttachment
from apps.inquiries.tests.factories import InquiryFactory
from apps.users.tests.factories import UserFactory
from common.constants import RoleChoices

pytestmark = pytest.mark.django_db

URL = "/api/v1/inquiries/"
ZOHO = "apps.inquiries.services.inquiry_service.sync_inquiry_to_zoho.delay"

JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"\x00" * 64
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
PDF = b"%PDF-1.7\n" + b"\x00" * 64


def jpeg(name="photo.jpg", content=JPEG):
    return SimpleUploadedFile(name, content, content_type="image/jpeg")


def payload(**files):
    return {
        "name": "Sara",
        "email": "sara@example.com",
        "phone": "+966501234567",
        "service_type": "OTHER",
        # Multipart carries `details` as a JSON string; the JSONField reads it.
        "details": json.dumps({"licence_type": "booklet", "licence_category": "B"}),
        **files,
    }


def stored_files(root):
    root = Path(root)
    return [p for p in root.rglob("*") if p.is_file()] if root.exists() else []


def post(data):
    with patch(ZOHO):
        return APIClient().post(URL, data, format="multipart")


def test_documents_are_saved_with_the_request():
    response = post(
        payload(
            attachment_personal_photo=jpeg("me.jpg"),
            attachment_driving_licence=SimpleUploadedFile("licence.png", PNG),
            attachment_passport=SimpleUploadedFile("passport.pdf", PDF),
        )
    )

    assert response.status_code == 201, response.data
    assert response.data["details"]["licence_category"] == "B"
    kinds = {a["kind"]: a for a in response.data["attachments"]}
    assert set(kinds) == {"personal_photo", "driving_licence", "passport"}
    assert kinds["passport"]["content_type"] == "application/pdf"
    assert kinds["passport"]["original_name"] == "passport.pdf"
    # No URL of any kind goes out with the listing.
    assert all("file" not in a and "url" not in a for a in response.data["attachments"])


def test_documents_land_in_private_storage_and_never_in_media():
    post(payload(attachment_passport=SimpleUploadedFile("passport.pdf", PDF)))

    files = stored_files(settings.PRIVATE_MEDIA_ROOT)
    assert len(files) == 1
    assert files[0].read_bytes() == PDF
    # A random stored name, not the customer's.
    assert files[0].name != "passport.pdf" and files[0].suffix == ".pdf"
    assert stored_files(settings.MEDIA_ROOT) == []


def test_private_files_have_no_url():
    post(payload(attachment_passport=SimpleUploadedFile("passport.pdf", PDF)))
    attachment = InquiryAttachment.objects.get()
    with pytest.raises(ValueError):
        attachment.file.url  # noqa: B018


def test_a_json_request_still_works_without_documents():
    with patch(ZOHO):
        response = APIClient().post(
            URL,
            {
                "name": "Omar",
                "email": "omar@example.com",
                "phone": "+966501234568",
                "service_type": "FLIGHT",
            },
        )
    assert response.status_code == 201
    assert response.data["attachments"] == []


@pytest.mark.parametrize(
    "upload",
    [
        # A page renamed to look like a photo.
        SimpleUploadedFile("photo.jpg", b"<html><script>alert(1)</script></html>"),
        # Real JPEG bytes under a type that is not accepted.
        SimpleUploadedFile("photo.svg", JPEG),
        # A PDF claiming to be a photo: the name and the bytes must agree.
        SimpleUploadedFile("photo.jpg", PDF),
        SimpleUploadedFile("photo.heic", b"\x00\x00\x00\x18ftypheic"),
    ],
    ids=["html-as-jpg", "svg", "pdf-as-jpg", "heic"],
)
def test_a_file_that_is_not_what_it_claims_is_refused(upload):
    response = post(payload(attachment_personal_photo=upload))

    assert response.status_code == 400
    assert "attachment_personal_photo" in response.data["error"]["details"]
    assert Inquiry.objects.count() == 0
    assert stored_files(settings.PRIVATE_MEDIA_ROOT) == []


def test_an_oversized_file_is_refused():
    with patch("apps.inquiries.serializers.attachment.MAX_ATTACHMENT_BYTES", len(JPEG) - 1):
        response = post(payload(attachment_passport=jpeg()))

    assert response.status_code == 400
    assert "too large" in str(response.data["error"]["details"]["attachment_passport"])
    assert Inquiry.objects.count() == 0


def test_nothing_is_kept_when_a_document_fails_to_save():
    real_save = InquiryAttachment.save
    calls = {"n": 0}

    def flaky_save(self, *args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 2:
            raise OSError("disk full")
        return real_save(self, *args, **kwargs)

    with patch.object(InquiryAttachment, "save", flaky_save), pytest.raises(OSError):
        post(
            payload(
                attachment_personal_photo=jpeg(),
                attachment_passport=SimpleUploadedFile("passport.pdf", PDF),
            )
        )

    assert Inquiry.objects.count() == 0
    assert InquiryAttachment.objects.count() == 0
    # The first document had already been written; it must not stay behind.
    assert stored_files(settings.PRIVATE_MEDIA_ROOT) == []


def test_deleting_an_attachment_removes_its_file():
    post(payload(attachment_passport=SimpleUploadedFile("passport.pdf", PDF)))
    assert len(stored_files(settings.PRIVATE_MEDIA_ROOT)) == 1

    Inquiry.objects.get().delete()

    assert InquiryAttachment.objects.count() == 0
    assert stored_files(settings.PRIVATE_MEDIA_ROOT) == []


def make_attachment(inquiry=None, name="جواز.pdf", content=PDF):
    inquiry = inquiry or InquiryFactory()
    attachment = InquiryAttachment(
        inquiry=inquiry,
        kind="passport",
        original_name=name,
        content_type="application/pdf",
        size=len(content),
    )
    attachment.file.save(name, ContentFile(content), save=False)
    attachment.save()
    return attachment


def download_url(attachment, inquiry_id=None):
    return f"{URL}{inquiry_id or attachment.inquiry_id}/attachments/{attachment.pk}/"


def staff_client(role=RoleChoices.SALES):
    client = APIClient()
    client.force_authenticate(UserFactory(role=role))
    return client


def test_sales_staff_can_download_a_document():
    attachment = make_attachment()

    response = staff_client().get(download_url(attachment))

    assert response.status_code == 200
    assert b"".join(response.streaming_content) == PDF
    assert response["Content-Type"] == "application/pdf"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert response["Cache-Control"] == "private, no-store"
    assert response["Content-Disposition"].startswith("attachment;")
    # The customer's own (Arabic) file name, encoded for the header.
    assert "filename*=utf-8''" in response["Content-Disposition"]


def test_the_public_cannot_download_a_document():
    attachment = make_attachment()
    assert APIClient().get(download_url(attachment)).status_code == 401


def test_an_editor_cannot_download_a_document():
    attachment = make_attachment()
    response = staff_client(RoleChoices.EDITOR).get(download_url(attachment))
    assert response.status_code == 403


def test_a_document_is_only_reachable_through_its_own_inquiry():
    attachment = make_attachment()
    other = InquiryFactory()

    response = staff_client().get(download_url(attachment, inquiry_id=other.pk))

    assert response.status_code == 404


def test_a_file_missing_from_disk_is_a_404_not_a_500():
    attachment = make_attachment()
    Path(attachment.file.path).unlink()

    response = staff_client().get(download_url(attachment))

    assert response.status_code == 404


def test_staff_see_the_documents_on_the_inquiry():
    attachment = make_attachment()

    response = staff_client().get(f"{URL}{attachment.inquiry_id}/")

    assert response.status_code == 200
    assert response.data["attachments"] == [
        {
            "id": attachment.pk,
            "kind": "passport",
            "original_name": "جواز.pdf",
            "content_type": "application/pdf",
            "size": len(PDF),
            "extraction_status": "",
            "extracted_data": {},
            "created_at": response.data["attachments"][0]["created_at"],
        }
    ]
