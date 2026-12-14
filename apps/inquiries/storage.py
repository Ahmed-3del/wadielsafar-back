import os

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.utils.deconstruct import deconstructible


@deconstructible
class PrivateMediaStorage(FileSystemStorage):
    """Files customers send with an enquiry: passport scans, licences, photos.

    Kept out of MEDIA_ROOT on purpose. nginx serves everything under /media/
    to anyone with the URL, which is right for the website's pictures and
    wrong for a passport. These files have no URL at all: staff download them
    through an authenticated API endpoint, and nothing else can reach them.

    The location is read from settings on every access, not frozen when the
    model loads, so tests can point it at a temporary directory.
    """

    def __init__(self):
        # Owner and group only: unlike MEDIA_ROOT, nothing but the app reads
        # these, so the world-readable defaults have no reason to apply.
        super().__init__(file_permissions_mode=0o640, directory_permissions_mode=0o750)

    @property
    def base_location(self):
        return settings.PRIVATE_MEDIA_ROOT

    @property
    def location(self):
        return os.path.abspath(self.base_location)

    @property
    def base_url(self):
        # None makes Storage.url() refuse, so no code path can build a link.
        return None


private_storage = PrivateMediaStorage()
