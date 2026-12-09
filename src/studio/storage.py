"""File storage on Cloudflare R2."""
from django.conf import settings


def media_url(name):
    """Files are served by the site at MEDIA_URL + their storage name (see studio.views.media)."""
    return f"{settings.MEDIA_URL.rstrip('/')}/{name.lstrip('/')}"


try:
    from django_cf.storage import R2Storage
except ImportError:  # django-cf only imports inside Cloudflare Workers
    R2Storage = None

if R2Storage is not None:

    class R2MediaStorage(R2Storage):
        """
        django-cf's R2 storage also puts its folder ("media") into file URLs,
        which gave /media/media/... links that pointed at nothing. The storage
        adds the folder itself when it reads a file, so URLs must not include it.
        """

        def url(self, name):
            return media_url(name)
