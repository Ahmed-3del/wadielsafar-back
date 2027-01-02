from django.db import migrations

# Activities & Tours has a request page of its own on the website now, like
# the other add-ons, so its tile stops pointing at /packages. Filed and offered
# the way those are: under "other", and as a choice on the contact form, which
# is also what lets the page file a request against it (the API only accepts a
# service the form offers).
#
# Matched on everything the seed gave it, so a tile an editor has already
# re-pointed or re-filed is left as they set it.
SLUG = "activities-tours"
SEEDED = {"link": "/packages", "service_type": "PACKAGE", "is_on_contact_form": False}
OWN_PAGE = {"link": "", "service_type": "OTHER", "is_on_contact_form": True}


def to_own_page(apps, schema_editor):
    Service = apps.get_model("services", "Service")
    Service.objects.filter(slug=SLUG, **SEEDED).update(**OWN_PAGE)


def back_to_packages(apps, schema_editor):
    Service = apps.get_model("services", "Service")
    Service.objects.filter(slug=SLUG, **OWN_PAGE).update(**SEEDED)


class Migration(migrations.Migration):

    dependencies = [
        ("services", "0006_use_illustrated_service_icons"),
    ]

    operations = [
        migrations.RunPython(to_own_page, back_to_packages),
    ]
