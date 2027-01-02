import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

pytestmark = pytest.mark.django_db(transaction=True)

BEFORE = [("services", "0006_use_illustrated_service_icons")]
AFTER = [("services", "0007_activities_own_request_page")]


def migrate(targets):
    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    executor.migrate(targets)
    return executor.loader.project_state(targets).apps


def rows(apps):
    Service = apps.get_model("services", "Service")
    return {
        row["slug"]: (row["link"], row["service_type"], row["is_on_contact_form"])
        for row in Service.objects.values("slug", "link", "service_type", "is_on_contact_form")
    }


def test_the_activities_tile_leads_to_its_own_page_and_back():
    """Only the tile as the seed left it moves: one an editor has re-pointed
    keeps their link."""
    old_apps = migrate(BEFORE)
    Service = old_apps.get_model("services", "Service")
    Service.objects.create(
        name_ar="أ",
        name_en="Activities & Tours",
        slug="activities-tours",
        link="/packages",
        service_type="PACKAGE",
        is_on_contact_form=False,
    )
    Service.objects.create(
        name_ar="ت",
        name_en="Instant Visa",
        slug="instant-visa",
        link="/visas",
        service_type="VISA",
        is_on_contact_form=False,
    )

    new_apps = migrate(AFTER)
    assert rows(new_apps) == {
        "activities-tours": ("", "OTHER", True),
        "instant-visa": ("/visas", "VISA", False),
    }

    old_apps = migrate(BEFORE)
    assert rows(old_apps)["activities-tours"] == ("/packages", "PACKAGE", False)

    migrate(AFTER)


def test_a_re_pointed_activities_tile_is_left_alone():
    old_apps = migrate(BEFORE)
    Service = old_apps.get_model("services", "Service")
    Service.objects.create(
        name_ar="أ",
        name_en="Activities & Tours",
        slug="activities-tours",
        link="/offers",
        service_type="PACKAGE",
        is_on_contact_form=False,
    )

    new_apps = migrate(AFTER)
    assert rows(new_apps)["activities-tours"] == ("/offers", "PACKAGE", False)
