"""Read the text of a passport a customer attached, on our own server.

RapidOCR (PaddleOCR's models run through ONNX Runtime) finds and reads the
lines of text; mrz.py turns the passport's machine-readable zone into fields.
Nothing leaves the server, and nothing is paid per page.

This reads text only. It does not judge whether a passport is genuine.
"""

from __future__ import annotations

import logging
import threading

from django.conf import settings

from apps.inquiries.models import AttachmentKindChoices, ExtractionStatusChoices, InquiryAttachment
from apps.inquiries.services.mrz import find_td3

logger = logging.getLogger(__name__)

_engine = None
_engine_lock = threading.Lock()


def _ocr_engine():
    """One engine per process, made on first use: loading the models takes a
    second or two and some memory, which a web worker that never reads a
    passport should not pay."""
    global _engine
    if _engine is None:
        with _engine_lock:
            if _engine is None:
                from rapidocr import RapidOCR

                _engine = RapidOCR(
                    params={
                        "Global.log_level": "warning",
                        # Bounded, so one passport cannot take every core
                        # from the web workers sharing the machine.
                        "EngineConfig.onnxruntime.intra_op_num_threads": settings.PASSPORT_OCR_THREADS,
                        "EngineConfig.onnxruntime.inter_op_num_threads": 1,
                    }
                )
    return _engine


def _as_image(data: bytes, content_type: str):
    """What the OCR engine reads: the bytes of a photo, or a PDF's first page
    drawn as one."""
    if content_type != "application/pdf":
        return data
    import pypdfium2

    pdf = pypdfium2.PdfDocument(data)
    try:
        # About 200 dpi: enough for the MRZ's small type, not so much that a
        # scanned page becomes slow to read.
        return pdf[0].render(scale=200 / 72).to_pil()
    finally:
        pdf.close()


def read_text_lines(data: bytes, content_type: str) -> list[str]:
    """Every line of text the engine finds, top to bottom."""
    result = _ocr_engine()(_as_image(data, content_type))
    return list(result.txts or [])


def read_passport(attachment: InquiryAttachment) -> InquiryAttachment:
    """Read a passport attachment and keep what was found on it.

    Always ends with a settled status (done, not found or failed), never an
    exception: a reading is a convenience for staff, and the photo is still
    there to read by eye.
    """
    if attachment.kind != AttachmentKindChoices.PASSPORT:
        return attachment
    try:
        with attachment.file.open("rb") as handle:
            data = handle.read()
        mrz = find_td3(read_text_lines(data, attachment.content_type))
    except Exception:
        logger.exception("Reading passport attachment %s failed", attachment.pk)
        attachment.extraction_status = ExtractionStatusChoices.FAILED
        attachment.extracted_data = {}
    else:
        if mrz is None:
            attachment.extraction_status = ExtractionStatusChoices.NOT_FOUND
            attachment.extracted_data = {}
        else:
            attachment.extraction_status = ExtractionStatusChoices.DONE
            attachment.extracted_data = mrz.as_dict()
    attachment.save(update_fields=["extraction_status", "extracted_data", "updated_at"])
    return attachment


def enqueue_passport_reading(attachment: InquiryAttachment) -> bool:
    """Read it in the background, so the customer's request is not held up by
    OCR. False when the queue could not take it: the attachment then stays
    pending, and staff can ask for it again from the panel."""
    from apps.inquiries.tasks import read_passport_attachment

    try:
        read_passport_attachment.delay(attachment.pk)
    except Exception:
        logger.exception("Could not enqueue the passport reading for attachment %s", attachment.pk)
        return False
    return True


def request_passport_reading(attachment: InquiryAttachment) -> InquiryAttachment:
    """Staff asked to read (or read again) a passport.

    Queued like an upload, so the OCR models load in the worker rather than in
    every web process. Only with the queue down is it read here and now, so the
    button never leaves staff waiting on nothing.
    """
    attachment.extraction_status = ExtractionStatusChoices.PENDING
    attachment.extracted_data = {}
    attachment.save(update_fields=["extraction_status", "extracted_data", "updated_at"])
    if not enqueue_passport_reading(attachment):
        return read_passport(attachment)
    # An eager queue (local development) has already settled it.
    attachment.refresh_from_db(fields=["extraction_status", "extracted_data", "updated_at"])
    return attachment
