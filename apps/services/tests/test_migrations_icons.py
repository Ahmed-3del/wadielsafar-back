import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

pytestmark = pytest.mark.django_db(transaction=True)

BEFORE = [("services", "0005_alter_service_icon")]
AFTER = [("services", "0006_use_illustrated_service_icons")]


def migrate(targets):
    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    executor.migrate(targets)
    return executor.loader.project_state(targets).apps


def test_the_home_tiles_move_onto_the_illustrated_marks_and_back():
    """Only a tile that is still on its old mark moves: one an editor has
    already re-pointed, or another service using the same key, is left as it
    is."""
    old_apps = migrate(BEFORE)
    Service = old_apps.get_model("services", "Service")
    Service.objects.create(name_ar="س", name_en="Car rental", slug="car-rental", icon="car")
    Service.objects.create(name_ar="ت", name_en="Visa", slug="instant-visa", icon="plane")
    Service.objects.create(name_ar="ف", name_en="Other", slug="limousine", icon="car")

    new_apps = migrate(AFTER)
    icons = dict(new_apps.get_model("services", "Service").objects.values_list("slug", "icon"))
    assert icons == {"car-rental": "car-rental", "instant-visa": "plane", "limousine": "car"}

    old_apps = migrate(BEFORE)
    icons = dict(old_apps.get_model("services", "Service").objects.values_list("slug", "icon"))
    assert icons == {"car-rental": "car", "instant-visa": "plane", "limousine": "car"}

    migrate(AFTER)
