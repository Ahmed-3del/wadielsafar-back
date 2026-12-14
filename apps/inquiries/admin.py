from django.contrib import admin

from apps.inquiries.models import Inquiry, InquiryAttachment


class InquiryAttachmentInline(admin.TabularInline):
    """Listed so an admin can see what came with a request. The file itself
    is left out: it has no URL by design, and staff open it from the panel."""

    model = InquiryAttachment
    # The status only: what was read off a passport is shown in the panel.
    fields = ("kind", "original_name", "content_type", "size", "extraction_status", "created_at")
    readonly_fields = fields
    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Inquiry)
class InquiryAdmin(admin.ModelAdmin):
    list_display = ("name", "email", "phone", "service_type", "status", "source", "created_at")
    list_filter = ("status", "service_type", "source")
    search_fields = ("name", "email", "phone")
    readonly_fields = ("created_at", "updated_at")
    inlines = (InquiryAttachmentInline,)
