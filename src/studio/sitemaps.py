from django.contrib.sitemaps import Sitemap
from django.urls import reverse

from .models import Service


class StaticSitemap(Sitemap):
    changefreq = "monthly"

    def items(self):
        return [
            "studio:home", "studio:services", "studio:outsourcing", "studio:product_photo_editing",
            "studio:clothing_photo_editing", "studio:image_masking", "studio:guides", "studio:work", "studio:pricing", "studio:process",
            "studio:about", "studio:faq", "studio:free_test", "studio:contact",
            "studio:privacy", "studio:terms", "studio:refunds",
        ]

    def location(self, item):
        return reverse(item)

    def priority(self, item):
        return {
            "studio:home": 1.0, "studio:outsourcing": 0.8, "studio:product_photo_editing": 0.8,
            "studio:clothing_photo_editing": 0.8, "studio:image_masking": 0.8,
        }.get(item, 0.6)


class ServiceSitemap(Sitemap):
    changefreq = "monthly"
    priority = 0.8

    def items(self):
        return Service.objects.filter(is_active=True)


class GuideSitemap(Sitemap):
    changefreq = "monthly"
    priority = 0.7

    def items(self):
        from .content import GUIDES

        return GUIDES

    def location(self, guide):
        return reverse("studio:guide_detail", args=[guide["slug"]])

    def lastmod(self, guide):
        return guide["updated"]
