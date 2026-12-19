"""
IndexNow: tell Bing (and Yandex, Seznam, Naver and others) which pages exist or just changed,
so they don't have to find them on their own. Google doesn't use it; Search Console covers Google.

The key isn't a secret: search engines check it by reading https://<site>/<key>.txt.
"""
import json
import logging
from urllib.parse import urlparse

from django.conf import settings
from django.urls import reverse

from . import http

log = logging.getLogger(__name__)
# Bing's own IndexNow address. The shared api.indexnow.org answered 429 to the Worker's requests;
# Bing passes what it receives on to the other IndexNow search engines.
ENDPOINT = "https://www.bing.com/indexnow"

# What each answer from IndexNow means, for the message in HQ.
ANSWERS = {
    200: "received",
    202: "received; the key is still being checked",
    400: "the request was malformed",
    403: "the key wasn't accepted",
    422: "some addresses aren't on this site",
    429: "too many requests, try again later",
}


def base_url():
    return settings.STUDIO["site_url"].rstrip("/")


def site_urls():
    """Every public page in the sitemap, as full addresses."""
    from .sitemaps import ServiceSitemap, StaticSitemap

    pages = StaticSitemap()
    urls = [base_url() + pages.location(name) for name in pages.items()]
    urls += [base_url() + s.get_absolute_url() for s in ServiceSitemap().items()]
    return urls


def submit(urls):
    """Send the addresses to IndexNow. Returns (HTTP status, what it means)."""
    urls = list(dict.fromkeys(urls))[:10000]
    key = settings.INDEXNOW_KEY
    payload = {"host": urlparse(base_url()).hostname, "key": key, "keyLocation": f"{base_url()}/{key}.txt", "urlList": urls}
    headers = {"Content-Type": "application/json; charset=utf-8", "User-Agent": f"ZenEditsIndexNow/1.0 (+{base_url()})"}
    status, _ = http.request("POST", ENDPOINT, headers, json.dumps(payload))
    return status, ANSWERS.get(status, f"unexpected answer {status}")


def pages_for(instance):
    """The public pages an edit in the admin changes."""
    from .models import FAQ, PortfolioItem, Service, ServicePrice, Testimonial

    paths = []
    if isinstance(instance, Service):
        paths = [instance.get_absolute_url(), reverse("studio:services"), reverse("studio:pricing")]
    elif isinstance(instance, ServicePrice):
        paths = [instance.service.get_absolute_url(), reverse("studio:pricing")]
    elif isinstance(instance, PortfolioItem):
        paths = [reverse("studio:work"), reverse("studio:home")]
    elif isinstance(instance, FAQ):
        paths = [reverse("studio:faq")]
    elif isinstance(instance, Testimonial):
        paths = [reverse("studio:home"), reverse("studio:outsourcing")]
    return [base_url() + p for p in paths]


def notify_change(instance):
    """After an admin edit on the live site: tell search engines, never break the save."""
    if not getattr(settings, "ON_CLOUDFLARE", False):
        return
    try:
        urls = pages_for(instance)
        if urls:
            status, meaning = submit(urls)
            log.info("IndexNow %s for %s: %s", status, urls, meaning)
    except Exception:  # noqa: BLE001 - a failed ping must not stop the edit
        log.warning("IndexNow ping failed for %r", instance, exc_info=True)
