from django.db import migrations

# The eight add-on tiles under the home page search, moved onto the client's
# illustrated marks (added in 0005). Matched on slug *and* the icon they carry
# today, so a tile someone has already re-pointed, or a different service that
# happens to use one of the old keys, is left alone. An uploaded image still
# wins over the icon on the website, so a tile with one keeps showing it until
# the image is removed in the panel.
ILLUSTRATED = [
    ("car-rental", "car", "car-rental"),
    ("airport-transfers", "transfer", "airport-transfer"),
    ("international-licence", "licence", "international-licence"),
    ("travel-insurance", "shield", "travel-insurance"),
    ("internet-packages", "sim", "sim-internet"),
    ("activities-tours", "ticket", "activities-tours"),
    ("instant-visa", "passport", "instant-visa"),
    ("travel-consultation", "headset", "free-consultation"),
]


def use_illustrated(apps, schema_editor):
    Service = apps.get_model("services", "Service")
    for slug, old, new in ILLUSTRATED:
        Service.objects.filter(slug=slug, icon=old).update(icon=new)


def back_to_plain(apps, schema_editor):
    Service = apps.get_model("services", "Service")
    for slug, old, new in ILLUSTRATED:
        Service.objects.filter(slug=slug, icon=new).update(icon=old)


class Migration(migrations.Migration):

    dependencies = [
        ("services", "0005_alter_service_icon"),
    ]

    operations = [
        migrations.RunPython(use_illustrated, back_to_plain),
    ]
