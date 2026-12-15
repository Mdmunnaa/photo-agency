"""Keeps finished public pages in memory for a few minutes, for visitors who aren't signed in.

Each Cloudflare Worker instance answers many requests in a row, so a page that was just built
can be sent again without asking the database (in another region) or rendering the templates.
Nothing personal is kept: requests with a login session or pending messages skip the cache,
and pages that set a cookie (every page with a form does, for its CSRF token) aren't stored.
"""
import time

from urllib.parse import urlsplit

from django.conf import settings
from django.http import HttpResponse, HttpResponsePermanentRedirect
from django.utils.cache import patch_vary_headers

_PAGES = {}
_MAX_PAGES = 200
_SKIP_PREFIXES = ("/admin", "/portal", "/hq", "/account", "/media", "/setup", "/static")

# Browsers may show a public page they loaded in the last minute again without asking, and for
# ten minutes show their copy at once while fetching a fresh one in the background. Only for
# visitors who aren't signed in ("Vary: Cookie": signing in makes it a different page).
BROWSER_CACHE = "private, max-age=60, stale-while-revalidate=600"


def clear():
    _PAGES.clear()


class CanonicalHost:
    """Sends www.zenedits.com, and the old workers.dev address (REDIRECT_HOSTS), to zenedits.com
    (the host in SITE_URL), keeping the path.

    One address means one set of login cookies, a Google sign-in that returns to the address
    registered with Google, and one site in search results instead of two copies.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        canonical = urlsplit(settings.STUDIO.get("site_url", "")).hostname
        host = request.META.get("HTTP_HOST", "").split(":")[0].lower()
        if canonical and host != canonical and (host == f"www.{canonical}" or host in settings.REDIRECT_HOSTS):
            response = HttpResponsePermanentRedirect(f"https://{canonical}{request.get_full_path()}")
            if request.method not in ("GET", "HEAD"):
                response.status_code = 308  # keeps the method and form data
            return response
        return self.get_response(request)


_served = 0  # requests answered by this copy of the Worker


class ServerTiming:
    """Adds a Server-Timing header: how long Django took, and whether this copy of the Worker had
    just started (shown in the browser's developer tools, and used to check the site's speed)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        global _served
        start = time.perf_counter()
        response = self.get_response(request)
        _served += 1
        parts = [f"app;dur={(time.perf_counter() - start) * 1000:.1f}", f'copy;desc="request {_served}"']
        if _served == 1:
            from config import boot

            if boot.refresh_ms is not None:
                state = "fresh" if boot.settings_fresh() else "stale"
                parts.append(f'boot;dur={boot.refresh_ms:.1f};desc="settings {state}"')
        response["Server-Timing"] = ", ".join(parts)
        return response


class AnonymousPageCache:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        seconds = getattr(settings, "PAGE_CACHE_SECONDS", 0)
        if not seconds or not self._eligible(request):
            return self.get_response(request)

        key = request.get_full_path()
        now = time.monotonic()
        hit = _PAGES.get(key)
        if hit and hit[0] > now:
            status, headers, body = hit[1]
            response = HttpResponse(body, status=status)
            for name, value in headers:
                response[name] = value
            response["X-Page-Cache"] = "hit"
            return response

        response = self.get_response(request)
        if self._storable(response):
            if "Cache-Control" not in response:
                response["Cache-Control"] = BROWSER_CACHE
            patch_vary_headers(response, ["Cookie"])
            if len(_PAGES) >= _MAX_PAGES:
                _PAGES.clear()
            headers = [(k, v) for k, v in response.items() if k.lower() not in ("set-cookie", "content-length")]
            _PAGES[key] = (now + seconds, (response.status_code, headers, response.content))
        return response

    @staticmethod
    def _eligible(request):
        if request.method not in ("GET", "HEAD"):
            return False
        if request.path.startswith(_SKIP_PREFIXES):
            return False
        cookies = request.COOKIES
        return settings.SESSION_COOKIE_NAME not in cookies and "messages" not in cookies

    @staticmethod
    def _storable(response):
        return (
            response.status_code == 200
            and not response.streaming
            and not response.cookies
            and response.get("Content-Type", "").startswith("text/html")
            and "private" not in response.get("Cache-Control", "")
            and "no-cache" not in response.get("Cache-Control", "")
        )
