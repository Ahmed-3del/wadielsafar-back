import io
import json
from pathlib import Path
from unittest.mock import patch

import pytest
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image, ImageDraw, ImageFont
from rest_framework.test import APIClient

from apps.inquiries.models import InquiryAttachment
from apps.inquiries.services import passport_reader
from apps.inquiries.services.passport_reader import read_passport
from apps.inquiries.tasks import read_passport_attachment
from apps.inquiries.tests.factories import InquiryFactory
from apps.users.tests.factories import UserFactory
from common.constants import RoleChoices

pytestmark = pytest.mark.django_db

URL = "/api/v1/inquiries/"
ZOHO = "apps.inquiries.services.inquiry_service.sync_inquiry_to_zoho.delay"
READ_LATER = "apps.inquiries.tasks.read_passport_attachment.delay"
OCR = "apps.inquiries.services.passport_reader.read_text_lines"

# The ICAO 9303 specimen passport: a made-up person, no real data.
LINE1 = "P<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<"
LINE2 = "L898902C36UTO7408122F1204159ZE184226B<<<<<10"
PAGE_TEXT = ["PASSPORT", "UTOPIA", "ERIKSSON", "ANNA MARIA", LINE1, LINE2]

JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"\x00" * 64


def make_attachment(kind="passport", content=JPEG, content_type="image/jpeg", name="p.jpg"):
    attachment = InquiryAttachment(
        inquiry=InquiryFactory(),
        kind=kind,
        original_name=name,
        content_type=content_type,
        size=len(content),
    )
    attachment.file.save(name, ContentFile(content), save=False)
    attachment.save()
    return attachment


def staff_client(role=RoleChoices.SALES):
    client = APIClient()
    client.force_authenticate(UserFactory(role=role))
    return client


def read_url(attachment):
    return f"{URL}{attachment.inquiry_id}/attachments/{attachment.pk}/read/"


# --- Reading -----------------------------------------------------------------


def test_a_readable_passport_keeps_its_fields():
    attachment = make_attachment()

    with patch(OCR, return_value=PAGE_TEXT):
        read_passport(attachment)

    attachment.refresh_from_db()
    assert attachment.extraction_status == "done"
    data = attachment.extracted_data
    assert data["surname"] == "ERIKSSON"
    assert data["given_names"] == "ANNA MARIA"
    assert data["passport_number"] == "L898902C3"
    assert data["nationality"] == "UTO"
    assert data["date_of_birth"] == "1974-08-12"
    assert data["expiry_date"] == "2012-04-15"
    assert data["sex"] == "F"
    assert data["all_checks_pass"] is True


def test_a_page_without_an_mrz_is_not_found():
    attachment = make_attachment()

    with patch(OCR, return_value=["A PHOTO OF A CAT"]):
        read_passport(attachment)

    attachment.refresh_from_db()
    assert attachment.extraction_status == "not_found"
    assert attachment.extracted_data == {}


def test_an_ocr_error_is_a_failed_reading_not_an_exception():
    attachment = make_attachment()

    with patch(OCR, side_effect=RuntimeError("model missing")):
        read_passport(attachment)

    attachment.refresh_from_db()
    assert attachment.extraction_status == "failed"
    assert attachment.extracted_data == {}


def test_a_missing_file_is_a_failed_reading():
    attachment = make_attachment()
    Path(attachment.file.path).unlink()

    with patch(OCR) as ocr:
        read_passport(attachment)

    ocr.assert_not_called()
    assert attachment.extraction_status == "failed"


def test_only_passports_are_read():
    attachment = make_attachment(kind="driving_licence")

    with patch(OCR) as ocr:
        read_passport(attachment)

    ocr.assert_not_called()
    attachment.refresh_from_db()
    assert attachment.extraction_status == ""


def test_a_pdf_is_read_from_its_first_page():
    buffer = io.BytesIO()
    Image.new("RGB", (300, 200), "white").save(buffer, "PDF")

    image = passport_reader._as_image(buffer.getvalue(), "application/pdf")

    assert isinstance(image, Image.Image)
    # Drawn at about 200 dpi, larger than the page's own 72.
    assert image.width > 300


def test_the_task_reads_the_attachment():
    attachment = make_attachment()

    with patch(OCR, return_value=PAGE_TEXT):
        assert read_passport_attachment(attachment.pk) == "done"


def test_the_task_skips_an_attachment_that_is_gone():
    assert read_passport_attachment(987654) is None


# --- On upload ---------------------------------------------------------------


def upload(**files):
    data = {
        "name": "Sara",
        "email": "sara@example.com",
        "phone": "+966501234567",
        "service_type": "OTHER",
        "details": json.dumps({"licence_type": "booklet"}),
        **files,
    }
    with patch(ZOHO):
        return APIClient().post(URL, data, format="multipart")


def test_an_uploaded_passport_is_queued_for_reading_once_saved(
    django_capture_on_commit_callbacks,
):
    with patch(READ_LATER) as read_later, django_capture_on_commit_callbacks(execute=True):
        response = upload(
            attachment_passport=SimpleUploadedFile("passport.jpg", JPEG),
            attachment_personal_photo=SimpleUploadedFile("me.jpg", JPEG),
        )

    assert response.status_code == 201
    passport = InquiryAttachment.objects.get(kind="passport")
    read_later.assert_called_once_with(passport.pk)
    assert passport.extraction_status == "pending"
    # Nothing is read off the other documents.
    assert InquiryAttachment.objects.get(kind="personal_photo").extraction_status == ""


def test_the_website_is_not_sent_what_was_read():
    # Outside a test's transaction on_commit runs at once, and an eager queue
    # then reads the passport before the response is built.
    with (
        patch("django.db.transaction.on_commit", side_effect=lambda func, *a, **k: func()),
        patch(READ_LATER, side_effect=read_passport_attachment),
        patch(OCR, return_value=PAGE_TEXT),
    ):
        response = upload(attachment_passport=SimpleUploadedFile("passport.jpg", JPEG))

    assert response.status_code == 201
    assert InquiryAttachment.objects.get().extraction_status == "done"
    [attachment] = response.data["attachments"]
    assert "extracted_data" not in attachment
    assert "extraction_status" not in attachment


def test_a_queue_that_is_down_still_saves_the_request(django_capture_on_commit_callbacks):
    with (
        patch(READ_LATER, side_effect=ConnectionError("redis down")),
        django_capture_on_commit_callbacks(execute=True),
    ):
        response = upload(attachment_passport=SimpleUploadedFile("passport.jpg", JPEG))

    assert response.status_code == 201
    assert InquiryAttachment.objects.get().extraction_status == "pending"


# --- Staff -------------------------------------------------------------------


def test_staff_see_what_was_read_on_the_inquiry():
    attachment = make_attachment()
    with patch(OCR, return_value=PAGE_TEXT):
        read_passport(attachment)

    response = staff_client().get(f"{URL}{attachment.inquiry_id}/")

    [listed] = response.data["attachments"]
    assert listed["extraction_status"] == "done"
    assert listed["extracted_data"]["passport_number"] == "L898902C3"


def test_staff_can_queue_a_passport_to_be_read_again():
    attachment = make_attachment()
    attachment.extraction_status = "failed"
    attachment.save()

    with patch(READ_LATER) as read_later:
        response = staff_client().post(read_url(attachment))

    assert response.status_code == 202
    assert response.data["id"] == attachment.pk
    assert response.data["extraction_status"] == "pending"
    read_later.assert_called_once_with(attachment.pk)


def test_with_the_queue_down_staff_get_the_reading_straight_away():
    attachment = make_attachment()

    with (
        patch(READ_LATER, side_effect=ConnectionError("redis down")),
        patch(OCR, return_value=PAGE_TEXT),
    ):
        response = staff_client().post(read_url(attachment))

    assert response.status_code == 202
    assert response.data["extraction_status"] == "done"
    assert response.data["extracted_data"]["surname"] == "ERIKSSON"


def test_only_a_passport_can_be_read():
    attachment = make_attachment(kind="driving_licence")

    with patch(READ_LATER) as read_later:
        response = staff_client().post(read_url(attachment))

    assert response.status_code == 400
    assert "kind" in response.data["error"]["details"]
    read_later.assert_not_called()


def test_reading_goes_through_the_attachments_own_inquiry():
    attachment = make_attachment()
    other = InquiryFactory()

    response = staff_client().post(f"{URL}{other.pk}/attachments/{attachment.pk}/read/")

    assert response.status_code == 404


@pytest.mark.parametrize(
    ("client", "expected"),
    [(APIClient, 401), (lambda: staff_client(RoleChoices.EDITOR), 403)],
    ids=["public", "editor"],
)
def test_only_sales_staff_can_ask_for_a_reading(client, expected):
    attachment = make_attachment()

    with patch(READ_LATER) as read_later:
        response = client().post(read_url(attachment))

    assert response.status_code == expected
    read_later.assert_not_called()


# --- The real engine ---------------------------------------------------------


def mrz_page(image_format):
    """A plain page with the specimen MRZ typed on it, in Pillow's own font, so
    the test needs no font files from the machine it runs on."""
    font = ImageFont.load_default(size=40)
    page = Image.new("RGB", (1400, 260), "white")
    draw = ImageDraw.Draw(page)
    draw.text((30, 40), LINE1, font=font, fill="black")
    draw.text((30, 140), LINE2, font=font, fill="black")
    buffer = io.BytesIO()
    page.save(buffer, image_format)
    return buffer.getvalue()


@pytest.mark.parametrize(
    ("image_format", "content_type", "name"),
    [("PNG", "image/png", "p.png"), ("PDF", "application/pdf", "p.pdf")],
    ids=["photo", "pdf"],
)
def test_the_ocr_engine_reads_a_passport_on_this_server(image_format, content_type, name):
    pytest.importorskip("rapidocr")
    attachment = make_attachment(
        content=mrz_page(image_format), content_type=content_type, name=name
    )

    read_passport(attachment)

    assert attachment.extraction_status == "done", attachment.extracted_data
    assert attachment.extracted_data["surname"] == "ERIKSSON"
    assert attachment.extracted_data["passport_number"] == "L898902C3"
    assert attachment.extracted_data["all_checks_pass"] is True
