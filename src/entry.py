"""Cloudflare Workers entry point: hands every request to Django."""
import os

from django_cf import DjangoCF
from workers import WorkerEntrypoint

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")


class Default(DjangoCF, WorkerEntrypoint):
    def get_app(self):
        from config.wsgi import application

        return application
