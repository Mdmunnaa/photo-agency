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

    async def email(self, message, *_):
        """Mail to the studio address (Cloudflare Email Routing sends it here).

        Python Workers call this with (message, env, ctx); env is already self.env.
        The mail is read first, then a copy goes to each address in HQ's email settings (read
        straight from D1 so it works even if Django can't start), then it's stored for HQ's Email page.
        """
        raw = None
        try:
            from js import Response as JsResponse

            raw = (await JsResponse.new(message.raw).arrayBuffer()).to_py().tobytes()
        except Exception:
            print(f"Couldn't read the mail:\n{traceback.format_exc()}")
        addresses = []
        try:
            row = await self.env.DB.prepare("SELECT forward_to FROM hq_mailsettings ORDER BY id LIMIT 1").first()
            # The Workers SDK hands back the row as a plain dict (JsDict); older versions as a JS object.
            data = row if isinstance(row, dict) or row is None else row.to_py()
            text = (data or {}).get("forward_to") or ""
            addresses = [a.strip() for a in text.replace(",", "\n").splitlines() if "@" in a.strip()]
        except Exception:
            print(traceback.format_exc())
        for address in addresses:
            try:
                await message.forward(address)
            except Exception:
                print(f"Couldn't forward to {address}:\n{traceback.format_exc()}")
        if raw is None:
            return
        try:
            boot.application()
            from hq import mail

            mail.receive(raw)
        except Exception:
            print(traceback.format_exc())
