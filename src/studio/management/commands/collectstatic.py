"""collectstatic, plus Cloudflare's cache rules (cloudflare/_headers -> public/_headers).

Workers Builds runs `manage.py collectstatic` before deploying, so this is where the
rules get into the published assets.
"""
import shutil

from django.conf import settings
from django.contrib.staticfiles.management.commands.collectstatic import Command as BaseCommand


class Command(BaseCommand):
    def handle(self, **options):
        result = super().handle(**options)
        source = settings.BASE_DIR / "cloudflare" / "_headers"
        target = settings.BASE_DIR / "public" / "_headers"
        if source.exists() and target.parent.exists():
            shutil.copyfile(source, target)
            if options.get("verbosity", 1):
                self.stdout.write("Copied cloudflare/_headers to public/_headers.")
        return result
