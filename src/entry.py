"""Cloudflare Workers entry point: hands every request to Django."""
import os
import traceback

from django_cf import handle_wsgi
from workers import Response, WorkerEntrypoint

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

# Start Django here, at the top level: Cloudflare runs this once when the Worker is deployed and
# keeps a memory snapshot of the result, so new copies of the Worker start ready (config/boot.py).
from config import boot  # noqa: E402

boot.prepare()


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        try:
            app = boot.application()
        except Exception as exc:  # e.g. a missing secret: say so instead of a bare Error 1101
            print(traceback.format_exc())
            return Response(
                f"The site isn't set up correctly yet: {exc}",
                status=500,
                headers={"content-type": "text/plain; charset=utf-8"},
            )
        return await handle_wsgi(request, app, self.env)
