import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

pytestmark = pytest.mark.django_db(transaction=True)

BEFORE = [("inquiries", "0008_inquiryattachment")]
AFTER = [("inquiries", "0009_flight_headcount")]


def migrate(targets):
    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    executor.migrate(targets)
    return executor.loader.project_state(targets).apps


def flight_rows(apps):
    InquiryField = apps.get_model("inquiries", "InquiryField")
    return list(
        InquiryField.objects.filter(service_type="FLIGHT", service__isnull=True)
        .order_by("order", "id")
        .values("key", "label_en", "min_value", "max_value", "is_required")
    )


def test_the_flight_form_asks_for_adults_children_and_infants_and_back():
    old_apps = migrate(BEFORE)
    InquiryField = old_apps.get_model("inquiries", "InquiryField")
    InquiryField.objects.filter(service_type="FLIGHT").delete()
    InquiryField.objects.create(
        service_type="FLIGHT", key="depart", label_ar="تاريخ المغادرة", label_en="Departure date",
        field_type="DATE", order=4,
    )
    InquiryField.objects.create(
        service_type="FLIGHT", key="passengers", label_ar="عدد المسافرين", label_en="Passengers",
        field_type="STEPPER", min_value=1, max_value=9, order=6,
    )

    rows = flight_rows(migrate(AFTER))
    assert [row["key"] for row in rows] == ["depart", "passengers", "children", "infants"]
    assert rows[1]["label_en"] == "Adults" and rows[1]["is_required"] is True
    assert (rows[2]["min_value"], rows[2]["max_value"]) == (0, 8)
    assert (rows[3]["min_value"], rows[3]["max_value"]) == (0, 4)

    rows = flight_rows(migrate(BEFORE))
    assert [row["key"] for row in rows] == ["depart", "passengers"]
    assert rows[1]["label_en"] == "Passengers" and rows[1]["is_required"] is False

    migrate(AFTER)


def test_a_question_renamed_in_the_panel_keeps_its_wording():
    old_apps = migrate(BEFORE)
    InquiryField = old_apps.get_model("inquiries", "InquiryField")
    InquiryField.objects.filter(service_type="FLIGHT").delete()
    InquiryField.objects.create(
        service_type="FLIGHT", key="passengers", label_ar="المسافرون", label_en="Travellers",
        field_type="STEPPER", min_value=1, max_value=9, order=0,
    )
    InquiryField.objects.create(
        service_type="FLIGHT", key="children", label_ar="أطفال", label_en="Kids",
        field_type="STEPPER", min_value=0, max_value=3, order=1,
    )

    rows = flight_rows(migrate(AFTER))
    assert [(row["key"], row["label_en"]) for row in rows] == [
        ("passengers", "Travellers"),
        ("children", "Kids"),
        ("infants", "Infants (under 2)"),
    ]


def test_an_unseeded_database_is_left_for_the_seeder():
    old_apps = migrate(BEFORE)
    old_apps.get_model("inquiries", "InquiryField").objects.filter(service_type="FLIGHT").delete()
    assert flight_rows(migrate(AFTER)) == []
