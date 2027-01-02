from unittest.mock import patch

import pytest
from rest_framework.test import APIClient

from apps.inquiries.models import Inquiry, InquiryField, InquiryServiceType
from apps.inquiries.tests.factories import InquiryFactory
from apps.services.tests.factories import ServiceFactory
from apps.users.tests.factories import UserFactory
from common.constants import InquiryStatusChoices, RoleChoices

pytestmark = pytest.mark.django_db


def test_public_can_create_inquiry():
    client = APIClient()
    with patch("apps.inquiries.services.inquiry_service.sync_inquiry_to_zoho.delay") as delay:
        response = client.post(
            "/api/v1/inquiries/",
            {
                "name": "Sara",
                "email": "sara@example.com",
                "phone": "+966501234567",
                "service_type": "PACKAGE",
                "message": "Looking for a Turkey package.",
            },
        )
    assert response.status_code == 201
    assert response.data["status"] == "NEW"
    delay.assert_called_once_with(response.data["id"])


def test_a_request_needs_a_phone_but_not_an_email():
    """A call-back or WhatsApp request from the flight form sends a name and a
    phone number only."""
    client = APIClient()
    with patch("apps.inquiries.services.inquiry_service.sync_inquiry_to_zoho.delay"):
        response = client.post(
            "/api/v1/inquiries/",
            {"name": "Sara", "phone": "+966501234567", "service_type": "FLIGHT"},
        )
        missing_phone = client.post(
            "/api/v1/inquiries/", {"name": "Sara", "service_type": "FLIGHT"}
        )
    assert response.status_code == 201
    assert Inquiry.objects.get(pk=response.data["id"]).email == ""
    assert missing_phone.status_code == 400
    assert "phone" in missing_phone.data["error"]["details"]


def test_lead_capture_succeeds_when_the_broker_is_unreachable():
    client = APIClient()
    with patch(
        "apps.inquiries.services.inquiry_service.sync_inquiry_to_zoho.delay",
        side_effect=OSError("broker unreachable"),
    ):
        response = client.post(
            "/api/v1/inquiries/",
            {
                "name": "Omar",
                "email": "omar@example.com",
                "phone": "+966501234568",
                "service_type": "FLIGHT",
            },
        )
    assert response.status_code == 201


def test_public_cannot_list_inquiries():
    InquiryFactory()
    client = APIClient()
    response = client.get("/api/v1/inquiries/")
    assert response.status_code == 401


def test_sales_staff_can_list_and_update_status():
    sales = UserFactory(role=RoleChoices.SALES)
    inquiry = InquiryFactory(status=InquiryStatusChoices.NEW)
    client = APIClient()
    client.force_authenticate(user=sales)

    list_response = client.get("/api/v1/inquiries/")
    assert list_response.status_code == 200
    assert list_response.data["count"] == 1

    update_response = client.patch(f"/api/v1/inquiries/{inquiry.pk}/", {"status": "CONTACTED"})
    assert update_response.status_code == 200
    inquiry.refresh_from_db()
    assert inquiry.status == InquiryStatusChoices.CONTACTED


# ------------------------------------------------------- contact form fields


def test_anyone_can_read_the_contact_form_questions():
    """The public contact form renders them, so they cannot be staff-only."""
    InquiryField.objects.create(
        service_type="FLIGHT", key="from", label_ar="من", label_en="From"
    )

    response = APIClient().get("/api/v1/inquiries/fields/")

    assert response.status_code == 200
    assert response.data["count"] == 1


def test_the_public_cannot_change_what_the_form_asks():
    response = APIClient().post(
        "/api/v1/inquiries/fields/",
        {"service_type": "FLIGHT", "key": "from", "label_ar": "من", "label_en": "From"},
    )

    assert response.status_code in (401, 403)


def test_a_choice_field_needs_the_same_options_in_both_languages():
    """The website zips the two lists by position, so a missing line would put
    an Arabic label on an English answer."""
    client = APIClient()
    client.force_authenticate(user=UserFactory(role=RoleChoices.EDITOR))

    response = client.post(
        "/api/v1/inquiries/fields/",
        {
            "service_type": "FLIGHT",
            "key": "cabin",
            "label_ar": "الدرجة",
            "label_en": "Cabin",
            "field_type": "SELECT",
            "options_ar": "سياحية\nأعمال",
            "options_en": "Economy",
        },
    )

    assert response.status_code == 400


def test_options_are_served_zipped_for_the_form_to_render():
    client = APIClient()
    client.force_authenticate(user=UserFactory(role=RoleChoices.EDITOR))
    client.post(
        "/api/v1/inquiries/fields/",
        {
            "service_type": "HOTEL",
            "key": "stars",
            "label_ar": "التصنيف",
            "label_en": "Rating",
            "field_type": "SELECT",
            "options_ar": "5 نجوم\n4 نجوم",
            "options_en": "5 stars\n4 stars",
        },
    )

    row = APIClient().get("/api/v1/inquiries/fields/").data["results"][0]

    assert row["options"] == [
        {"ar": "5 نجوم", "en": "5 stars"},
        {"ar": "4 نجوم", "en": "4 stars"},
    ]


def test_two_services_can_ask_the_same_question():
    """`key` is unique per service, not globally: a flight and a cruise both
    have a departure date and both file it under the same name."""
    InquiryField.objects.create(
        service_type="FLIGHT", key="depart", label_ar="المغادرة", label_en="Departure"
    )
    InquiryField.objects.create(
        service_type="CRUISE", key="depart", label_ar="الإبحار", label_en="Sailing"
    )

    assert InquiryField.objects.count() == 2


def test_a_date_cannot_be_bounded_by_itself():
    client = APIClient()
    client.force_authenticate(user=UserFactory(role=RoleChoices.EDITOR))

    response = client.post(
        "/api/v1/inquiries/fields/",
        {
            "service_type": "FLIGHT",
            "key": "depart",
            "label_ar": "المغادرة",
            "label_en": "Departure",
            "field_type": "DATE",
            "not_before": "depart",
        },
    )

    assert response.status_code == 400


def test_a_stepper_keeps_its_bounds_through_the_api():
    """The − and + buttons stop at these, so they have to survive the round
    trip exactly as an editor set them."""
    client = APIClient()
    client.force_authenticate(user=UserFactory(role=RoleChoices.EDITOR))

    response = client.post(
        "/api/v1/inquiries/fields/",
        {
            "service_type": "HOTEL",
            "key": "rooms",
            "label_ar": "الغرف",
            "label_en": "Rooms",
            "field_type": "STEPPER",
            "min_value": 1,
            "max_value": 6,
        },
    )

    assert response.status_code == 201, response.data
    assert (response.data["min_value"], response.data["max_value"]) == (1, 6)


def test_a_conditional_question_carries_its_rule():
    """"Ask for a return date only on a round trip" is a row, not code."""
    client = APIClient()
    client.force_authenticate(user=UserFactory(role=RoleChoices.EDITOR))

    response = client.post(
        "/api/v1/inquiries/fields/",
        {
            "service_type": "FLIGHT",
            "key": "return",
            "label_ar": "العودة",
            "label_en": "Return",
            "field_type": "DATE",
            "show_when_key": "trip_type",
            "show_when_value": "Round trip",
        },
    )

    assert response.status_code == 201, response.data
    assert response.data["show_when_key"] == "trip_type"
    assert response.data["show_when_value"] == "Round trip"


def test_a_segmented_question_needs_its_options_in_both_languages():
    """Segmented and checkbox lists are zipped by position the same way a
    dropdown is, so they are held to the same rule."""
    client = APIClient()
    client.force_authenticate(user=UserFactory(role=RoleChoices.EDITOR))

    response = client.post(
        "/api/v1/inquiries/fields/",
        {
            "service_type": "FLIGHT",
            "key": "trip_type",
            "label_ar": "نوع الرحلة",
            "label_en": "Trip type",
            "field_type": "SEGMENTED",
            "options_ar": "ذهاب وعودة\nذهاب فقط",
            "options_en": "Round trip",
        },
    )

    assert response.status_code == 400


def test_the_contact_form_reads_its_service_list_without_signing_in():
    """The list is what the public form draws its dropdown from, so it has to
    be readable by an anonymous visitor."""
    InquiryServiceType.objects.create(value="FLIGHT", label_ar="طيران", label_en="Flight", order=0)

    response = APIClient().get("/api/v1/inquiries/service-types/")

    assert response.status_code == 200
    assert [row["value"] for row in response.data["results"]] == ["FLIGHT"]


def test_a_service_switched_off_leaves_the_form_but_stays_in_the_panel():
    InquiryServiceType.objects.create(value="FLIGHT", label_ar="طيران", label_en="Flight")
    InquiryServiceType.objects.create(
        value="CRUISE", label_ar="رحلة بحرية", label_en="Cruise", is_active=False
    )

    public = APIClient().get("/api/v1/inquiries/service-types/")
    assert [row["value"] for row in public.data["results"]] == ["FLIGHT"]

    editor = APIClient()
    editor.force_authenticate(user=UserFactory(role=RoleChoices.EDITOR))
    assert editor.get("/api/v1/inquiries/service-types/").data["count"] == 2


def test_the_service_list_comes_back_in_the_order_the_panel_set():
    InquiryServiceType.objects.create(value="VISA", label_ar="تأشيرة", label_en="Visa", order=2)
    InquiryServiceType.objects.create(value="FLIGHT", label_ar="طيران", label_en="Flight", order=1)

    response = APIClient().get("/api/v1/inquiries/service-types/")

    assert [row["value"] for row in response.data["results"]] == ["FLIGHT", "VISA"]


def test_a_service_outside_the_enquiry_column_is_refused():
    """Every entry files enquiries under its value, so a made-up one would file
    them somewhere the panel cannot read back."""
    client = APIClient()
    client.force_authenticate(user=UserFactory(role=RoleChoices.EDITOR))

    response = client.post(
        "/api/v1/inquiries/service-types/",
        {"value": "SAFARI", "label_ar": "سفاري", "label_en": "Safari"},
    )

    assert response.status_code == 400


def test_the_public_cannot_edit_the_service_list():
    row = InquiryServiceType.objects.create(value="FLIGHT", label_ar="طيران", label_en="Flight")

    response = APIClient().patch(
        f"/api/v1/inquiries/service-types/{row.id}/", {"label_en": "Cheap flights"}
    )

    assert response.status_code == 401


# ------------------------------------------- what the contact form offers ---


def test_the_form_offers_the_base_types_and_the_services_switched_on():
    """"Other" is a bad answer to give someone who came for travel insurance."""
    InquiryServiceType.objects.create(value="FLIGHT", label_ar="طيران", label_en="Flight")
    ServiceFactory(
        name_en="Travel Insurance",
        name_ar="تأمين السفر",
        service_type="OTHER",
        is_on_contact_form=True,
    )
    ServiceFactory(name_en="Instant Visa", name_ar="تأشيرة", is_on_contact_form=False)

    response = APIClient().get("/api/v1/inquiries/form-services/")

    assert response.status_code == 200
    offered = [(row["kind"], row["label_en"]) for row in response.data]
    assert offered == [("TYPE", "Flight"), ("SERVICE", "Travel Insurance")]


def test_the_services_come_after_the_types():
    """So the form opens on flights, not on whichever add-on sorts first."""
    InquiryServiceType.objects.create(
        value="FLIGHT", label_ar="طيران", label_en="Flight", order=0
    )
    ServiceFactory(name_en="Airport Transfers", name_ar="تنقلات", is_on_contact_form=True)

    orders = [row["order"] for row in APIClient().get("/api/v1/inquiries/form-services/").data]

    assert orders == sorted(orders)


def test_a_service_switched_off_is_not_offered():
    ServiceFactory(name_en="Retired Service", name_ar="خدمة", is_on_contact_form=True, is_active=False)

    assert APIClient().get("/api/v1/inquiries/form-services/").data == []


def test_an_enquiry_records_which_service_it_came_through():
    service = ServiceFactory(
        name_en="Travel Insurance", name_ar="تأمين", service_type="OTHER", is_on_contact_form=True
    )

    with patch("apps.inquiries.services.inquiry_service.sync_inquiry_to_zoho.delay"):
        response = APIClient().post(
            "/api/v1/inquiries/",
            {
                "name": "Sara",
                "email": "sara@example.com",
                "phone": "+966501234567",
                "service_type": "OTHER",
                "service": service.id,
            },
        )

    assert response.status_code == 201, response.data
    assert Inquiry.objects.get(id=response.data["id"]).service_id == service.id


def test_an_enquiry_cannot_name_a_service_the_form_does_not_offer():
    """Anything arriving here for a hidden service is a hand-edited payload."""
    service = ServiceFactory(name_en="Hidden", name_ar="مخفي", is_on_contact_form=False)

    response = APIClient().post(
        "/api/v1/inquiries/",
        {
            "name": "Sara",
            "email": "sara@example.com",
            "phone": "+966501234567",
            "service_type": "OTHER",
            "service": service.id,
        },
    )

    assert response.status_code == 400


# ------------------------------------------------ one service's questions ---


def test_a_question_can_belong_to_one_service():
    service = ServiceFactory(name_en="Travel Insurance", name_ar="تأمين", is_on_contact_form=True)
    client = APIClient()
    client.force_authenticate(user=UserFactory(role=RoleChoices.EDITOR))

    response = client.post(
        "/api/v1/inquiries/fields/",
        {
            "service": service.id,
            "key": "cover_start",
            "label_ar": "بداية التغطية",
            "label_en": "Cover starts",
            "field_type": "DATE",
        },
    )

    assert response.status_code == 201, response.data
    assert response.data["service"] == service.id
    assert response.data["service_type"] == ""


def test_a_question_must_belong_to_something():
    """A question attached to neither is asked of nobody."""
    client = APIClient()
    client.force_authenticate(user=UserFactory(role=RoleChoices.EDITOR))

    response = client.post(
        "/api/v1/inquiries/fields/",
        {"key": "orphan", "label_ar": "يتيم", "label_en": "Orphan", "field_type": "TEXT"},
    )

    assert response.status_code == 400


def test_two_services_can_ask_the_same_question_key():
    """"start_date" means something to both, and they are separate forms."""
    first = ServiceFactory(name_en="Insurance", name_ar="تأمين", is_on_contact_form=True)
    second = ServiceFactory(name_en="Car Rental", name_ar="سيارة", is_on_contact_form=True)
    client = APIClient()
    client.force_authenticate(user=UserFactory(role=RoleChoices.EDITOR))

    for service in (first, second):
        response = client.post(
            "/api/v1/inquiries/fields/",
            {
                "service": service.id,
                "key": "start_date",
                "label_ar": "تاريخ البدء",
                "label_en": "Start date",
                "field_type": "DATE",
            },
        )
        assert response.status_code == 201, response.data

    assert InquiryField.objects.filter(key="start_date").count() == 2


def test_one_service_cannot_ask_the_same_question_twice():
    service = ServiceFactory(name_en="Insurance", name_ar="تأمين", is_on_contact_form=True)
    InquiryField.objects.create(
        service=service, key="start_date", label_ar="تاريخ", label_en="Start", field_type="DATE"
    )
    client = APIClient()
    client.force_authenticate(user=UserFactory(role=RoleChoices.EDITOR))

    response = client.post(
        "/api/v1/inquiries/fields/",
        {
            "service": service.id,
            "key": "start_date",
            "label_ar": "تاريخ آخر",
            "label_en": "Start again",
            "field_type": "DATE",
        },
    )

    assert response.status_code == 400


def test_the_website_can_ask_for_one_service_s_questions():
    service = ServiceFactory(name_en="Insurance", name_ar="تأمين", is_on_contact_form=True)
    InquiryField.objects.create(
        service=service, key="cover_start", label_ar="بداية", label_en="Cover starts"
    )
    InquiryField.objects.create(
        service_type="FLIGHT", key="depart", label_ar="مغادرة", label_en="Departure"
    )

    response = APIClient().get(f"/api/v1/inquiries/fields/?service={service.id}")

    assert [row["key"] for row in response.data["results"]] == ["cover_start"]
