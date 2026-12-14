from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from apps.inquiries.filters.inquiry_filter import InquiryFilter
from apps.inquiries.models import AttachmentKindChoices, Inquiry
from apps.inquiries.permissions import InquiryAdminPermission
from apps.inquiries.serializers import (
    InquiryAttachmentSerializer,
    InquiryCreateSerializer,
    InquirySerializer,
    InquiryStatusUpdateSerializer,
)
from apps.inquiries.services import InquiryService
from apps.inquiries.services.passport_reader import request_passport_reading


class InquiryCreateThrottle(AnonRateThrottle):
    scope = "inquiry_create"


class InquiryViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """Public POST captures leads (the Phase 1 priority); everything else —
    viewing and progressing a lead through its pipeline — is staff-only.
    No delete: inquiries are never destroyed, only closed."""

    queryset = Inquiry.objects.select_related("destination", "service").prefetch_related(
        "attachments"
    )
    filterset_class = InquiryFilter
    search_fields = ("name", "email", "phone")

    def get_serializer_class(self):
        if self.action == "create":
            return InquiryCreateSerializer
        if self.action in ("update", "partial_update"):
            return InquiryStatusUpdateSerializer
        return InquirySerializer

    def get_permissions(self):
        if self.action == "create":
            return [AllowAny()]
        return [InquiryAdminPermission()]

    def get_throttles(self):
        if self.action == "create":
            return [InquiryCreateThrottle()]
        return []

    def perform_create(self, serializer):
        self.instance = InquiryService.create_inquiry(serializer.validated_data)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        output = InquirySerializer(self.instance, context={"public": True})
        headers = self.get_success_headers(output.data)
        return Response(output.data, status=status.HTTP_201_CREATED, headers=headers)

    def perform_update(self, serializer):
        InquiryService.update_status(serializer.instance, serializer.validated_data["status"])

    @action(detail=True, methods=["get"], url_path=r"attachments/(?P<attachment_id>[0-9]+)")
    def attachment(self, request, pk=None, attachment_id=None):
        """Download one document a customer sent. Staff only, through the same
        permission as the inquiry itself: these files have no other way out."""
        inquiry = self.get_object()
        attachment = get_object_or_404(inquiry.attachments, pk=attachment_id)
        try:
            handle = attachment.file.open("rb")
        except FileNotFoundError:
            raise NotFound("This file is missing from storage.") from None
        response = FileResponse(
            handle,
            as_attachment=True,
            filename=attachment.original_name,
            content_type=attachment.content_type,
        )
        # The type was checked against the file's bytes on upload; nosniff
        # stops a browser second-guessing it. no-store keeps passport scans out
        # of shared and browser caches.
        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = "private, no-store"
        return response

    @action(detail=True, methods=["post"], url_path=r"attachments/(?P<attachment_id>[0-9]+)/read")
    def read_attachment(self, request, pk=None, attachment_id=None):
        """Read the text of a passport attachment (again). Answers 202
        with the attachment; its extraction_status says when the reading is
        done, so the panel polls the inquiry until it is no longer pending."""
        inquiry = self.get_object()
        attachment = get_object_or_404(inquiry.attachments, pk=attachment_id)
        if attachment.kind != AttachmentKindChoices.PASSPORT:
            raise ValidationError({"kind": ["Only a passport has text to read."]})
        attachment = request_passport_reading(attachment)
        return Response(
            InquiryAttachmentSerializer(attachment).data, status=status.HTTP_202_ACCEPTED
        )
