"""Cloudflare Workers entry point: hands every request to Django."""
import os
import traceback

from django_cf import DjangoCF, handle_wsgi
from workers import Response, WorkerEntrypoint

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")


class Default(DjangoCF, WorkerEntrypoint):
    def get_app(self):
        from config.wsgi import application

        return application

    async def fetch(self, request):
        try:
            app = self.get_app()
        except Exception as exc:  # e.g. a missing secret: say so instead of a bare Error 1101
            print(traceback.format_exc())
            return Response(
                f"The site isn't set up correctly yet: {exc}",
                status=500,
                headers={"content-type": "text/plain; charset=utf-8"},
            )
        return await handle_wsgi(request, app, self.env)
