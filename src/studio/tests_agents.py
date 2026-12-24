import json
import re

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from .agents import html_to_markdown, wants_markdown
from .content import GUIDES
from .models import FAQ, Service


def ld_blocks(res):
    return [json.loads(b) for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>', res.content.decode(), re.S)]


class AgentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_studio", stdout=open("/dev/null", "w"))

    def test_llms_txt_says_who_we_are_with_live_prices(self):
        res = self.client.get("/llms.txt")
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res["Content-Type"].startswith("text/plain"))
        text = res.content.decode()
        self.assertTrue(text.startswith("# Zen Edits\n\n> Zen Edits is a photo editing studio"))
        self.assertIn("not a photo editing app", text)
        for service in Service.objects.filter(is_active=True):
            with self.subTest(service=service.slug):
                self.assertIn(f"[{service.title}](https://zenedits.com{service.get_absolute_url()})", text)
        for guide in GUIDES:
            self.assertIn(f"/guides/{guide['slug']}/", text)
        faq = FAQ.objects.first()
        self.assertIn(f"### {faq.question}", text)
        self.assertNotIn("\n\n\n", text)
        # A price change in the admin shows up straight away.
        price = Service.objects.get(slug="background-removal").prices.first()
        price.simple = "0.25"
        price.save()
        self.assertIn("from $0.25", self.client.get("/llms.txt").content.decode())

    def test_robots_welcomes_search_and_ai(self):
        robots = self.client.get("/robots.txt").content.decode()
        self.assertIn("Content-Signal: search=yes, ai-input=yes, ai-train=yes", robots)
        self.assertIn("https://zenedits.com/llms.txt", robots)
        self.assertIn("Disallow: /hq/", robots)
        self.assertNotIn("Disallow: /account/", robots)
        self.assertLess(robots.index("Disallow: /admin/"), robots.index("Allow: /"))

    def test_accept_header(self):
        self.assertFalse(wants_markdown("text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"))
        self.assertFalse(wants_markdown(""))
        self.assertFalse(wants_markdown("*/*"))
        self.assertTrue(wants_markdown("text/markdown"))
        self.assertTrue(wants_markdown("text/markdown, text/html;q=0.9"))
        self.assertFalse(wants_markdown("text/html, text/markdown;q=0.5"))
        self.assertFalse(wants_markdown("text/markdown;q=0"))
        self.assertFalse(wants_markdown("text/markdown;q=abc"))

    def test_pages_come_as_markdown_when_asked(self):
        pages = [reverse("studio:home"), reverse("studio:pricing"), reverse("studio:about"), reverse("studio:faq"),
                 Service.objects.first().get_absolute_url()]
        pages += [reverse("studio:guide_detail", args=[g["slug"]]) for g in GUIDES]
        for path in pages:
            with self.subTest(path=path):
                res = self.client.get(path, HTTP_ACCEPT="text/markdown")
                self.assertEqual(res.status_code, 200)
                self.assertEqual(res["Content-Type"], "text/markdown; charset=utf-8")
                self.assertIn("Accept", res["Vary"])
                text = res.content.decode()
                self.assertTrue(text.startswith("---\ntitle: "))
                self.assertIn(f"url: https://zenedits.com{path}", text)
                self.assertRegex(text, r"\n# \S")  # the page's own heading
                for junk in ("<", "{%", "Skip to content", "function(", "Open menu"):
                    self.assertNotIn(junk, text)
                self.assertGreater(int(res["X-Markdown-Tokens"]), 50)

    def test_browsers_still_get_html(self):
        res = self.client.get(reverse("studio:home"), HTTP_ACCEPT="text/html,*/*;q=0.8")
        self.assertTrue(res["Content-Type"].startswith("text/html"))
        self.assertIn("Accept", res["Vary"])
        # Private areas are never converted.
        res = self.client.get(reverse("portal:login"), HTTP_ACCEPT="text/markdown")
        self.assertTrue(res["Content-Type"].startswith("text/html"))
        # A missing page stays a normal 404.
        res = self.client.get("/no-such-page/", HTTP_ACCEPT="text/markdown")
        self.assertEqual(res.status_code, 404)

    def test_markdown_keeps_headings_lists_links_and_tables(self):
        html = """<html><head><title>T &amp; Co</title><meta name="description" content="About us"></head>
        <body><header><a href="/">Logo</a></header><main id="main">
        <h1>Big <em>title</em></h1><p>Hello <strong>world</strong>, see <a href="/pricing/">our prices</a>.</p>
        <ul><li>One</li><li>Two <i class="icon"></i></li></ul>
        <div hidden>secret</div><svg><text>art</text></svg><span aria-hidden="true">x</span>
        <table><tr><th>Service</th><th>Price</th></tr><tr><td>Cutout</td><td>$0.30</td></tr></table>
        <dl><div><dt>Team</dt><dd>50+</dd></div></dl>
        <details><summary>A question?</summary><p>An answer.</p></details>
        <p>From $1<span>What's included</span></p><span class="compare__tag">Before</span>
        <form><button>Send</button></form></main><footer>Foot</footer></body></html>"""
        md = html_to_markdown(html, "https://zenedits.com/x/")
        self.assertIn("title: T & Co", md)
        self.assertIn("description: About us", md)
        self.assertIn("# Big _title_", md)
        self.assertIn("Hello **world**, see [our prices](https://zenedits.com/pricing/).", md)
        self.assertIn("- One\n\n- Two", md)
        self.assertIn("| Service | Price |\n| --- | --- |\n| Cutout | $0.30 |", md)
        self.assertIn("**Team**", md)
        self.assertNotIn("****", md)
        self.assertIn("50+", md)
        self.assertIn("**A question?**\n\nAn answer.", md)
        self.assertIn("From $1 What's included", md)
        for gone in ("Before", "Logo", "secret", "art", "Send", "Foot", "x\n"):
            self.assertNotIn(gone, md)

    def test_structured_data(self):
        home = self.client.get(reverse("studio:home"))
        blocks = {b["@type"]: b for b in ld_blocks(home)}
        studio = blocks["ProfessionalService"]
        self.assertIn("not a photo editing app", studio["disambiguatingDescription"])
        self.assertEqual(studio["parentOrganization"]["name"], "Edumi")
        self.assertEqual(studio["contactPoint"]["email"], "hello@zenedits.com")
        self.assertIn("zenedits.com", studio["alternateName"])
        self.assertEqual(blocks["WebSite"]["url"], "https://zenedits.com/")
        pricing = self.client.get(reverse("studio:pricing"))
        faq = next(b for b in ld_blocks(pricing) if b["@type"] == "FAQPage")
        first = faq["mainEntity"][0]
        self.assertEqual(first["name"], "How much does photo editing cost per image?")
        self.assertIn("background removal from $0.30", first["acceptedAnswer"]["text"])
        self.assertContains(pricing, 'id="price-questions"')

    def test_about_has_the_short_version(self):
        res = self.client.get(reverse("studio:about"))
        self.assertContains(res, "Zen Edits at a glance")
        self.assertContains(res, "Up to 1,000 photos a day")
        self.assertContains(res, "from $0.30")

    def test_indexnow_includes_guides(self):
        from .indexnow import site_urls

        urls = site_urls()
        self.assertIn("https://zenedits.com/guides/ghost-mannequin-photography/", urls)
        self.assertEqual(len(urls), len(set(urls)))
