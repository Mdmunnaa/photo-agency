import hashlib
import time
from pathlib import Path

from django.conf import settings

from .models import Service

# The 24 patches of a standard photographic color chart, used as the brand motif.
COLOR_CHART = [
    "#735244", "#C29682", "#627A9D", "#576C43", "#8580B1", "#67BDAA",
    "#D67E2C", "#505BA6", "#C15A63", "#5E3C6C", "#9DBC40", "#E0A32E",
    "#383D96", "#469449", "#AF363C", "#E7C71F", "#BB5695", "#0885A1",
    "#F3F3F2", "#C8C8C8", "#A0A0A0", "#7A7A79", "#555555", "#343434",
]


VERSION_FILE = Path(__file__).with_name("asset_version.txt")


def compute_asset_version():
    """A short hash of the CSS, JS and font files, added to their links (?v=...) so browsers
    can keep them cached for a long time and still pick up every change."""
    digest = hashlib.sha1()
    found = False
    try:
        root = settings.SRC_DIR / "static"
        for path in sorted(root.rglob("*")):
            if path.suffix in {".css", ".js", ".woff2", ".svg"}:
                digest.update(path.read_bytes())
                found = True
    except Exception:
        found = False
    if not found:  # the files aren't readable on this server: never let a browser keep an old copy
        return str(int(time.time()))
    return digest.hexdigest()[:10]


def _asset_version():
    # The Worker can't read the CSS and JS files (they're published separately, as static
    # assets), so `manage.py collectstatic` writes their hash to asset_version.txt at build time.
    # Without that file every new copy of the Worker made up a new number, and browsers
    # downloaded the CSS and JS again.
    try:
        saved = "" if settings.DEBUG else VERSION_FILE.read_text().strip()
    except OSError:
        saved = ""
    return saved or compute_asset_version()


ASSET_V = _asset_version()


def studio(request):
    return {
        "STUDIO": settings.STUDIO,
        "COLOR_CHART": COLOR_CHART,
        "ASSET_V": ASSET_V,
        "nav_services": Service.objects.filter(is_active=True).only("title", "slug", "color"),
    }
