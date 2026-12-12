import pytest
from rest_framework.test import APIClient

from apps.pages.models import SearchTab
from apps.users.tests.factories import UserFactory
from common.constants import RoleChoices

pytestmark = pytest.mark.django_db

LIST_URL = "/api/v1/pages/search-tabs/"


def as_editor():
    client = APIClient()
    client.force_authenticate(user=UserFactory(role=RoleChoices.EDITOR))
    return client


def rows(response):
    return response.data["results"] if "results" in response.data else response.data


def url_for(key):
    return f"{LIST_URL}{SearchTab.objects.get(key=key).pk}/"


def test_every_tab_ships_on_everywhere_in_the_sites_order():
    """Deploying the table must not change what a visitor sees."""
    response = APIClient().get(LIST_URL)

    assert response.status_code == 200
    assert [row["key"] for row in rows(response)] == [
        "PACKAGES",
        "VISAS",
        "CRUISES",
        "HOTELS",
        "FLIGHTS",
    ]
    assert all(row["show_on_mobile"] and row["show_on_desktop"] for row in rows(response))


def test_public_still_sees_a_tab_that_is_switched_off():
    """The site lays the tab bar out from both switches on every row."""
    SearchTab.objects.filter(key="VISAS").update(show_on_mobile=False, show_on_desktop=False)

    response = APIClient().get(LIST_URL)

    visas = next(row for row in rows(response) if row["key"] == "VISAS")
    assert visas["show_on_mobile"] is False
    assert visas["show_on_desktop"] is False


def test_editor_can_hide_a_tab_on_mobile_only():
    response = as_editor().patch(url_for("CRUISES"), {"show_on_mobile": False}, format="json")

    assert response.status_code == 200, response.data
    tab = SearchTab.objects.get(key="CRUISES")
    assert tab.show_on_mobile is False
    assert tab.show_on_desktop is True


def test_editor_can_hide_a_tab_on_desktop_only():
    response = as_editor().patch(url_for("HOTELS"), {"show_on_desktop": False}, format="json")

    assert response.status_code == 200, response.data
    tab = SearchTab.objects.get(key="HOTELS")
    assert tab.show_on_mobile is True
    assert tab.show_on_desktop is False


def test_the_last_tab_on_mobile_cannot_be_switched_off():
    """The search would be left as a form with nothing saying what it is for."""
    SearchTab.objects.exclude(key="FLIGHTS").update(show_on_mobile=False)

    response = as_editor().patch(url_for("FLIGHTS"), {"show_on_mobile": False}, format="json")

    assert response.status_code == 400
    assert "show_on_mobile" in str(response.data)
    assert SearchTab.objects.get(key="FLIGHTS").show_on_mobile is True


def test_the_last_tab_on_desktop_cannot_be_switched_off():
    SearchTab.objects.exclude(key="PACKAGES").update(show_on_desktop=False)

    response = as_editor().patch(url_for("PACKAGES"), {"show_on_desktop": False}, format="json")

    assert response.status_code == 400
    assert "show_on_desktop" in str(response.data)


def test_the_last_tab_on_one_device_can_still_be_switched_off_on_the_other():
    """The guard is per device, not a ban on touching the last tab at all."""
    SearchTab.objects.exclude(key="FLIGHTS").update(show_on_mobile=False)

    response = as_editor().patch(url_for("FLIGHTS"), {"show_on_desktop": False}, format="json")

    assert response.status_code == 200, response.data


def test_the_key_cannot_be_rewritten():
    """Two rows for one tab would leave the site reading whichever came last."""
    as_editor().patch(url_for("VISAS"), {"key": "FLIGHTS"}, format="json")

    assert SearchTab.objects.filter(key="VISAS").exists()
    assert SearchTab.objects.filter(key="FLIGHTS").count() == 1


def test_public_cannot_switch_a_tab_off():
    response = APIClient().patch(url_for("VISAS"), {"show_on_mobile": False}, format="json")

    assert response.status_code in (401, 403)
    assert SearchTab.objects.get(key="VISAS").show_on_mobile is True


def test_tabs_cannot_be_created():
    response = as_editor().post(LIST_URL, {"key": "VISAS"}, format="json")

    assert response.status_code == 405


def test_tabs_cannot_be_deleted():
    assert as_editor().delete(url_for("VISAS")).status_code == 405


def test_every_tab_carries_a_readable_label():
    for row in rows(as_editor().get(LIST_URL)):
        assert row["label"] and row["label"] != row["key"]
