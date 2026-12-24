"""
IndexNow: tell Bing (and the search engines it shares with) which pages exist or just changed,
so they don't have to find them on their own. Google doesn't use it; Search Console covers Google.

Bing answers 429 to requests from the Worker (Cloudflare's shared addresses), so HQ sends the
pages from the staff member's own browser instead. The key isn't a secret: Bing checks it by
reading https://<site>/<key>.txt.
"""
from django.conf import settings

ENDPOINT = "https://www.bing.com/indexnow"


def base_url():
    return settings.STUDIO["site_url"].rstrip("/")


def site_urls():
    """Every public page in the sitemap, as full addresses."""
    from .sitemaps import GuideSitemap, ServiceSitemap, StaticSitemap

    pages = StaticSitemap()
    guides = GuideSitemap()
    urls = [base_url() + pages.location(name) for name in pages.items()]
    urls += [base_url() + s.get_absolute_url() for s in ServiceSitemap().items()]
    urls += [base_url() + guides.location(g) for g in guides.items()]
    return urls
