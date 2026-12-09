"""collectstatic, plus two files for the published assets:

- Cloudflare's cache rules (cloudflare/_headers -> public/_headers)
- robots.txt (public/robots.txt), so crawlers get it straight from the edge

Workers Builds runs `manage.py collectstatic` before deploying, so this is where they
get into the published assets.
"""
import shutil

from django.conf import settings
from django.template.loader import render_to_string
from django.contrib.staticfiles.management.commands.collectstatic import Command as BaseCommand


class Command(BaseCommand):
    def handle(self, **options):
        result = super().handle(**options)
        source = settings.BASE_DIR / "cloudflare" / "_headers"
        target = settings.BASE_DIR / "public" / "_headers"
        if source.exists() and target.parent.exists():
            shutil.copyfile(source, target)
            (target.parent / "robots.txt").write_text(render_to_string("robots.txt", {"STUDIO": settings.STUDIO}))
            if options.get("verbosity", 1):
                self.stdout.write("Wrote public/_headers and public/robots.txt.")
        return result
