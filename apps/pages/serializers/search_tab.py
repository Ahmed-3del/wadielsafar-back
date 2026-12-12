from rest_framework import serializers

from apps.pages.models import SearchTab

# Each switch, and how a validation message names the screens it covers.
DEVICE_FIELDS = (
    ("show_on_mobile", "mobile"),
    ("show_on_desktop", "desktop"),
)


class SearchTabSerializer(serializers.ModelSerializer):
    # The human name for the key, so the panel does not keep its own copy.
    label = serializers.CharField(source="get_key_display", read_only=True)

    class Meta:
        model = SearchTab
        fields = (
            "id",
            "key",
            "label",
            "order",
            "show_on_mobile",
            "show_on_desktop",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "key", "label", "order", "created_at", "updated_at")

    def validate(self, attrs):
        # Switching off the last tab on a device would leave the search there
        # with a form and nothing saying what it searches. Refused here rather
        # than patched over on the site, so the panel shows why.
        for field, device in DEVICE_FIELDS:
            if attrs.get(field, True):
                continue
            others = SearchTab.objects.filter(**{field: True})
            if self.instance is not None:
                others = others.exclude(pk=self.instance.pk)
            if not others.exists():
                raise serializers.ValidationError(
                    {field: f"At least one search tab has to stay visible on {device}."}
                )
        return attrs
