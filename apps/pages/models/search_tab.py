from django.db import models

from common.utilities import TimeStampedModel


class SearchTabChoices(models.TextChoices):
    """The tabs across the top of the homepage search.

    A key here needs a matching tab in the site's booking widget
    (src/components/booking/BookingWidget.tsx on the frontend). The frontend
    skips a key it does not recognise, so the two lists can be a deploy apart,
    but they belong together.
    """

    PACKAGES = "PACKAGES", "Packages"
    VISAS = "VISAS", "Visas"
    CRUISES = "CRUISES", "Cruises"
    HOTELS = "HOTELS", "Hotels"
    FLIGHTS = "FLIGHTS", "Flights"


class SearchTab(TimeStampedModel):
    """One tab on the homepage search, and the screens it shows on.

    Two switches rather than one: which services are worth a tab is a
    commercial call, and it is not always the same call on a phone, where the
    tabs share one row, as on a desktop, where they have room to spare. Both
    off hides the tab everywhere.

    "Mobile" is the site's own breakpoint for the search, under 1024px wide —
    phones and most tablets in portrait. The search folds into a pinned bar
    below that width, and that is the layout these switches are deciding for.
    """

    key = models.CharField(max_length=16, choices=SearchTabChoices.choices, unique=True)
    # Not editable yet: the site shows the tabs in this order, and it is seeded
    # to the order the site always had.
    order = models.PositiveIntegerField(default=0)
    show_on_mobile = models.BooleanField(default=True)
    show_on_desktop = models.BooleanField(default=True)

    class Meta:
        ordering = ("order", "key")

    def __str__(self):
        return self.get_key_display()
