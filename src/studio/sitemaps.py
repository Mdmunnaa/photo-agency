from django.contrib.sitemaps import Sitemap
from django.urls import reverse

from .models import Service


class StaticSitemap(Sitemap):
    changefreq = "monthly"

    def items(self):
        return [
            "studio:home", "studio:services", "studio:work", "studio:pricing", "studio:process",
            "studio:about", "studio:faq", "studio:free_test", "studio:contact",
            "studio:privacy", "studio:terms", "studio:refunds",
        ]

    def location(self, item):
        return reverse(item)

    def priority(self, item):
        return 1.0 if item == "studio:home" else 0.6


class ServiceSitemap(Sitemap):
    changefreq = "monthly"
    priority = 0.8

    def items(self):
        return Service.objects.filter(is_active=True)
