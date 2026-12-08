"""
WSGI entry point.

On a normal server: gunicorn config.wsgi:application --chdir src
On Cloudflare: src/entry.py hands this application to the Workers runtime.
"""
import os
import sys
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parent.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from django.core.wsgi import get_wsgi_application  # noqa: E402

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

application = get_wsgi_application()
