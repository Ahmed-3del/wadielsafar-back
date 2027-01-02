from django.db import migrations

# The flight form asks for adults, children and infants instead of one
# passenger count. The same rows as seed_inquiry_fields, for a database that
# already has the old ones: the seeder only runs when someone runs it.
#
# Careful with what an agent may have changed in the panel: the passenger
# question is renamed only while it still carries the seeded wording, and the
# two new questions are added only where they do not exist yet.

OLD_LABELS = {"label_ar": "عدد المسافرين", "label_en": "Passengers"}
NEW_LABELS = {"label_ar": "البالغين", "label_en": "Adults"}

NEW_FIELDS = [
    {
        "key": "children",
        "label_ar": "الأطفال (2-11)",
        "label_en": "Children (2-11)",
        "min_value": 0,
        "max_value": 8,
    },
    {
        "key": "infants",
        "label_ar": "الرضّع (أقل من 2)",
        "label_en": "Infants (under 2)",
        "min_value": 0,
        "max_value": 4,
    },
]


def forwards(apps, schema_editor):
    InquiryField = apps.get_model("inquiries", "InquiryField")
    flight = InquiryField.objects.filter(service_type="FLIGHT", service__isnull=True)

    passengers = flight.filter(key="passengers").first()
    # A database that was never seeded has no flight form to extend; the
    # seeder creates all three when it runs.
    if passengers is None:
        return
    if passengers.label_ar == OLD_LABELS["label_ar"] and passengers.label_en == OLD_LABELS["label_en"]:
        passengers.label_ar = NEW_LABELS["label_ar"]
        passengers.label_en = NEW_LABELS["label_en"]
        passengers.is_required = True
        passengers.save(update_fields=["label_ar", "label_en", "is_required"])

    # Straight after the adults, so the three read as one row.
    last = passengers.order
    for offset, spec in enumerate(NEW_FIELDS, start=1):
        if flight.filter(key=spec["key"]).exists():
            continue
        InquiryField.objects.create(
            service_type="FLIGHT",
            service=None,
            field_type="STEPPER",
            order=last + offset,
            is_active=True,
            **spec,
        )


def backwards(apps, schema_editor):
    InquiryField = apps.get_model("inquiries", "InquiryField")
    flight = InquiryField.objects.filter(service_type="FLIGHT", service__isnull=True)
    flight.filter(key__in=[spec["key"] for spec in NEW_FIELDS]).delete()
    flight.filter(key="passengers", **NEW_LABELS).update(is_required=False, **OLD_LABELS)


class Migration(migrations.Migration):

    dependencies = [
        ("inquiries", "0008_inquiryattachment"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
