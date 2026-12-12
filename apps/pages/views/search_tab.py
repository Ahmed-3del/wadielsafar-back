from rest_framework import viewsets

from apps.pages.models import SearchTab
from apps.pages.permissions import PagePermission
from apps.pages.serializers import SearchTabSerializer


class SearchTabViewSet(viewsets.ModelViewSet):
    """Which homepage search tabs show on mobile and on desktop.

    No create and no delete: each row is a tab the site ships, so a new row
    would have nothing behind it and a deleted one could not be switched back
    on. Editors only flip the two switches.

    Every row is public, switched off or not: the site needs both switches for
    each tab to lay the tab bar out, and a hidden tab is not a secret.
    """

    queryset = SearchTab.objects.all()
    serializer_class = SearchTabSerializer
    permission_classes = (PagePermission,)
    http_method_names = ("get", "patch", "put", "head", "options")
