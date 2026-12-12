from django.db import migrations, models

# Every tab on, on every screen, in the order the site already shows them, so
# deploying this changes nothing a visitor can see.
TABS = ["PACKAGES", "VISAS", "CRUISES", "HOTELS", "FLIGHTS"]


def seed(apps, schema_editor):
    SearchTab = apps.get_model("pages", "SearchTab")
    for order, key in enumerate(TABS):
        SearchTab.objects.get_or_create(key=key, defaults={"order": order})


def unseed(apps, schema_editor):
    apps.get_model("pages", "SearchTab").objects.all().delete()


class Migration(migrations.Migration):
    dependencies = [("pages", "0009_loyalty_home_section")]

    operations = [
        migrations.CreateModel(
            name="SearchTab",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "key",
                    models.CharField(
                        choices=[
                            ("PACKAGES", "Packages"),
                            ("VISAS", "Visas"),
                            ("CRUISES", "Cruises"),
                            ("HOTELS", "Hotels"),
                            ("FLIGHTS", "Flights"),
                        ],
                        max_length=16,
                        unique=True,
                    ),
                ),
                ("order", models.PositiveIntegerField(default=0)),
                ("show_on_mobile", models.BooleanField(default=True)),
                ("show_on_desktop", models.BooleanField(default=True)),
            ],
            options={
                "ordering": ("order", "key"),
            },
        ),
        migrations.RunPython(seed, unseed),
    ]
