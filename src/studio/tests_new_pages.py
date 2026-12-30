import json
import re

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from .content import GUIDES, LANDING_FAQS

NEW_GUIDES = ["shopify-product-image-size", "hair-masking-photoshop", "product-drop-shadow", "flat-lay-photography"]


def ld(res):
    return [json.loads(b) for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>', res.content.decode(), re.S)]


class NewPagesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_studio", stdout=open("/dev/null", "w"))

    def test_new_guides_render_with_their_facts_and_links(self):
        for slug in NEW_GUIDES:
            with self.subTest(slug=slug):
                res = self.client.get(reverse("studio:guide_detail", args=[slug]))
                self.assertEqual(res.status_code, 200)
                guide = next(g for g in GUIDES if g["slug"] == slug)
                self.assertContains(res, f"<title>{guide['seo_title']} | Zen Edits</title>", html=False)
                self.assertLessEqual(len(guide["seo_title"]), 60)
                self.assertLessEqual(len(guide["description"]), 170)
                types = {b["@type"] for b in ld(res)}
                self.assertIn("BreadcrumbList", types)
                self.assertContains(res, reverse("studio:free_test"))
        shopify = self.client.get(reverse("studio:guide_detail", args=["shopify-product-image-size"]))
        for fact in ("2048 × 2048", "5000 × 5000 pixels, or 25 megapixels", "Smaller than 20 MB"):
            self.assertContains(shopify, fact)
        hair = self.client.get(reverse("studio:guide_detail", args=["hair-masking-photoshop"]))
        self.assertContains(hair, reverse("studio:image_masking"))
        self.assertContains(hair, "Decontaminate Colors")

    def test_image_masking_page(self):
        res = self.client.get(reverse("studio:image_masking"))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "<h1 class=\"page-hero__title\">Image masking for hair, fur and glass</h1>", html=False)
        faq = next(b for b in ld(res) if b["@type"] == "FAQPage")
        self.assertEqual(len(faq["mainEntity"]), len(LANDING_FAQS["masking"]))
        self.assertNotContains(res, 'id="examples"')  # no borrowed samples
        self.assertContains(res, reverse("studio:guide_detail", args=["hair-masking-photoshop"]))
        home = self.client.get(reverse("studio:home"))
        self.assertContains(home, reverse("studio:image_masking"))

    def test_everything_new_is_findable(self):
        sitemap = self.client.get("/sitemap.xml").content.decode()
        llms = self.client.get("/llms.txt").content.decode()
        index = self.client.get(reverse("studio:guides")).content.decode()
        for slug in NEW_GUIDES:
            with self.subTest(slug=slug):
                self.assertIn(f"/guides/{slug}/</loc>", sitemap)
                self.assertIn(f"https://zenedits.com/guides/{slug}/", llms)
                self.assertIn(f"/guides/{slug}/", index)
        self.assertIn("/image-masking-service/</loc>", sitemap)
        self.assertIn("https://zenedits.com/image-masking-service/", llms)
        from .indexnow import site_urls

        self.assertIn("https://zenedits.com/image-masking-service/", site_urls())

    def test_answers_about_automatic_tools_agree(self):
        """The FAQ says automatic tools only help with rough first steps; no page may say 'never' or 'No.'."""
        product = dict(LANDING_FAQS["product"])["Do you use AI or automatic tools?"]
        self.assertTrue(product.startswith("Only for rough first steps"))
        self.assertTrue(dict(LANDING_FAQS["masking"])["Do you use AI or automatic tools?"].startswith("Only for"))
