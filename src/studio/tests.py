import hashlib
import shutil
import tempfile
import unittest

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from .limits import human_stamp
from .models import PortfolioItem, Service, TrialRequest

MEDIA = tempfile.mkdtemp()


@override_settings(MEDIA_ROOT=MEDIA)
class SiteTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_studio", stdout=open("/dev/null", "w"))

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def test_every_page_loads(self):
        names = ["home", "services", "work", "pricing", "process", "about", "faq",
                 "free_test", "free_test_thanks", "contact", "contact_thanks",
                 "privacy", "terms", "refunds"]
        for name in names:
            with self.subTest(page=name):
                self.assertEqual(self.client.get(reverse(f"studio:{name}")).status_code, 200)
        for service in Service.objects.all():
            with self.subTest(service=service.slug):
                self.assertEqual(self.client.get(service.get_absolute_url()).status_code, 200)
        self.assertEqual(self.client.get("/sitemap.xml").status_code, 200)
        self.assertEqual(self.client.get("/robots.txt").status_code, 200)

    def test_work_filter(self):
        res = self.client.get(reverse("studio:work") + "?type=jewelry-retouching")
        self.assertContains(res, "Chronograph watch")
        self.assertNotContains(res, "Denim jacket")

    def test_demo_pairs_hide_once_real_work_exists(self):
        self.assertTrue(all(i.is_demo for i in PortfolioItem.objects.for_display()))
        PortfolioItem.objects.create(
            title="Our real shoe", service=Service.objects.first(),
            before_url="https://example.com/a.jpg", after_url="https://example.com/b.jpg",
        )
        shown = list(PortfolioItem.objects.for_display())
        self.assertEqual([i.title for i in shown], ["Our real shoe"])

    def test_free_test_is_one_page(self):
        res = self.client.get(reverse("studio:free_test") + "?service=clipping-path")
        # Photo, job and sign-up on the same page, with the service already chosen.
        self.assertContains(res, "Drop your photo here")
        self.assertContains(res, "Your details")
        self.assertContains(res, 'name="password"')
        self.assertContains(res, "next=/free-test/")
        self.assertEqual(res.context["form"].initial["service"].slug, "clipping-path")
        # The old sign-up link for the free test leads here too.
        self.assertRedirects(self.client.get(reverse("portal:signup") + "?next=/free-test/"), reverse("studio:free_test"))

    def _free_test_data(self, **extra):
        data = {"name": "Ana Silva", "email": "Ana@Example.com", "password": "Very-long-pass-123", "company": "Silva Shoes",
                "volume": "once", "notes": "White background, soft shadow", **human_stamp()}
        data.update(extra)
        return data

    def test_free_test_signs_up_and_sends_the_photo_with_javascript(self):
        import json

        from portal.models import Attachment, Project

        url = reverse("studio:free_test")
        ajax = {"HTTP_X_REQUESTED_WITH": "fetch"}
        # No photo and no link: nothing is created.
        res = self.client.post(url, self._free_test_data(has_photo="0"), **ajax)
        self.assertEqual(res.status_code, 400)
        self.assertIn("photo", res.json()["errors"])
        self.assertFalse(Project.objects.exists())
        # Missing details are reported per field.
        res = self.client.post(url, self._free_test_data(has_photo="1", email="", password=""), **ajax)
        self.assertEqual(set(res.json()["errors"]), {"email", "password"})
        # All good: account, project and notes in one go, then the photo from the browser.
        res = self.client.post(url, self._free_test_data(has_photo="1"), **ajax)
        self.assertEqual(res.status_code, 200)
        d = res.json()
        project = Project.objects.get()
        self.assertEqual(d["project_url"], project.get_absolute_url())
        self.assertTrue(project.is_free_test)
        self.assertEqual(project.client.email, "ana@example.com")
        self.assertEqual(int(self.client.session["_auth_user_id"]), project.client_id)
        self.assertEqual(len(mail.outbox), 1)  # the studio hears about it straight away
        start = self.client.post(d["start_url"], json.dumps({"name": "shoe.tif", "size": 10}), content_type="application/json").json()
        self.client.post(start["upload"]["url"], {"file": SimpleUploadedFile("shoe.tif", b"0123456789")})
        self.assertEqual(self.client.post(start["done_url"]).status_code, 200)
        self.assertEqual(self.client.post(d["thread_url"], {"files": [start["id"]], "body": ""}).status_code, 200)
        self.assertTrue(Attachment.objects.get().message_id)
        self.assertEqual(len(mail.outbox), 1)  # one email per free test, not one per message
        # The same email can't sign up twice.
        self.client.logout()
        res = self.client.post(url, self._free_test_data(has_photo="1"), **ajax)
        self.assertIn("email", res.json()["errors"])

    def test_free_test_without_javascript(self):
        from portal.models import Project

        url = reverse("studio:free_test")
        res = self.client.post(url, self._free_test_data())
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Add your photo")
        res = self.client.post(url, self._free_test_data(photo=SimpleUploadedFile("shoe.jpg", b"jpegbytes")))
        project = Project.objects.get()
        self.assertRedirects(res, project.get_absolute_url())
        att = project.client_files().get()
        self.assertEqual(b"".join(self.client.get(att.get_download_url()).streaming_content), b"jpegbytes")
        self.assertEqual(len(mail.outbox), 1)
        # A link in the notes is enough when the file is too big to attach.
        self.client.logout()
        res = self.client.post(url, self._free_test_data(email="b@example.com", notes="Files: https://wetransfer.com/abc"))
        self.assertEqual(Project.objects.count(), 2)

    def test_free_test_is_one_project_per_account(self):
        import json

        from django.contrib.auth import get_user_model
        from portal.models import Project

        user = get_user_model().objects.create_user("ana@example.com", "ana@example.com", "Very-long-pass-123")
        self.client.force_login(user)
        res = self.client.post(reverse("studio:free_test"), {"volume": "once", "notes": "White background please, files at https://drive.google.com/x"})
        project = Project.objects.get()
        self.assertRedirects(res, project.get_absolute_url())
        self.assertTrue(project.is_free_test)
        self.assertEqual(len(mail.outbox), 1)
        # Second visit: already used.
        self.assertContains(self.client.get(reverse("studio:free_test")), "used your free test")
        # Only one photo can be uploaded.
        def upload(name):
            start = self.client.post(reverse("portal:file_start", args=[project.pk]),
                                     json.dumps({"name": name, "size": 10}), content_type="application/json")
            if start.status_code != 200:
                return start
            data = start.json()
            self.client.post(data["upload"]["url"], {"file": SimpleUploadedFile(name, b"0123456789")})
            return self.client.post(data["done_url"])
        self.assertEqual(upload("one.tif").status_code, 200)
        self.assertEqual(upload("two.tif").status_code, 400)
        self.assertEqual(project.client_files().count(), 1)

    @override_settings(ADMIN_SETUP_TOKEN="a-long-setup-token-123")
    def test_setup_admin_creates_admins(self):
        from django.contrib.auth import get_user_model

        url = reverse("setup_admin", args=["a-long-setup-token-123"])
        self.assertEqual(self.client.get(reverse("setup_admin", args=["wrong-token-xxxxxxxx"])).status_code, 404)
        self.assertEqual(self.client.get(url).status_code, 200)
        Service.objects.all().delete()  # a fresh site has no content yet
        res = self.client.post(url, {"username": "munna", "password1": "Very-long-pass-123", "password2": "Very-long-pass-123"})
        self.assertRedirects(res, reverse("admin:index"))
        self.assertTrue(get_user_model().objects.get(username="munna").is_superuser)
        self.assertTrue(Service.objects.exists())
        self.client.logout()
        # With the token still set, another admin can be added (e.g. after a forgotten password).
        res = self.client.get(url)
        self.assertContains(res, "Add an admin account")
        self.assertContains(res, "munna")
        res = self.client.post(url, {"username": "munna2", "password1": "Another-long-pass-456", "password2": "Another-long-pass-456"})
        self.assertRedirects(res, reverse("admin:index"))
        self.assertTrue(get_user_model().objects.get(username="munna2").is_superuser)
        self.client.logout()
        # Without the secret the page doesn't exist.
        with override_settings(ADMIN_SETUP_TOKEN=""):
            self.assertEqual(self.client.get(url).status_code, 404)

    @override_settings(ADMIN_SETUP_TOKEN="a-long-setup-token-123")
    def test_setup_finishes_content_if_admin_already_exists(self):
        from django.contrib.auth import get_user_model

        get_user_model().objects.create_superuser("masteradmin", password="Very-long-pass-123")
        Service.objects.all().delete()
        url = reverse("setup_admin", args=["a-long-setup-token-123"])
        self.assertRedirects(self.client.get(url), reverse("admin:index"), fetch_redirect_response=False)
        self.assertEqual(Service.objects.count(), 7)
        self.assertContains(self.client.get(url), "Add an admin account")

    def test_trial_files_are_private(self):
        from django.contrib.auth import get_user_model
        from django.core.files.base import ContentFile
        from django.core.files.storage import default_storage

        name = default_storage.save("trials/2026/12/secret.jpg", ContentFile(b"img"))
        public = default_storage.save("work/shoe.jpg", ContentFile(b"img"))
        self.assertEqual(self.client.get(f"/media/{name}").status_code, 404)
        self.assertEqual(self.client.get(f"/media/{public}").status_code, 200)
        staff = get_user_model().objects.create_user("staff", password="x", is_staff=True)
        self.client.force_login(staff)
        self.assertEqual(self.client.get(f"/media/{name}").status_code, 200)

    @unittest.skipUnless(hasattr(hashlib, "pbkdf2_hmac"), "needs hashlib's PBKDF2 to compare against")
    def test_password_hashes_match_djangos_format(self):
        from unittest import mock

        from django.contrib.auth.hashers import PBKDF2PasswordHasher

        from studio import hashers

        ours = hashers.CompatPBKDF2PasswordHasher()
        encoded = ours.encode("Very-long-pass-123", "abcdefghijklmnop", 1000)
        self.assertTrue(PBKDF2PasswordHasher().verify("Very-long-pass-123", encoded))

        # The Cloudflare path (Web Crypto) must give the same result as hashlib.
        def fake_webcrypto(password, salt, iterations):
            import hashlib

            return hashlib.pbkdf2_hmac("sha256", password, salt, iterations)

        with mock.patch.object(hashers, "HAS_NATIVE_PBKDF2", False), mock.patch.object(
            hashers, "webcrypto_pbkdf2_sha256", fake_webcrypto
        ):
            self.assertEqual(ours.encode("Very-long-pass-123", "abcdefghijklmnop", 1000), encoded)

    def test_contact_form(self):
        res = self.client.post(reverse("studio:contact"), {
            "name": "Ben", "email": "ben@example.com", "subject": "Monthly plan", "message": "Hi there", **human_stamp(),
        })
        self.assertRedirects(res, reverse("studio:contact_thanks"))
        self.assertEqual(len(mail.outbox), 1)


class StorageUrlTests(TestCase):
    def test_r2_urls_have_no_doubled_folder(self):
        from studio.storage import media_url

        self.assertEqual(media_url("trials/2026/12/a.png"), "/media/trials/2026/12/a.png")


@override_settings(PAGE_CACHE_SECONDS=60)
class PageCacheTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_studio", stdout=open("/dev/null", "w"))

    def setUp(self):
        from . import middleware
        middleware.clear()

    def test_public_pages_are_reused_for_signed_out_visitors(self):
        first = self.client.get(reverse("studio:faq"))
        second = self.client.get(reverse("studio:faq"))
        self.assertNotIn("X-Page-Cache", first)
        self.assertEqual(second["X-Page-Cache"], "hit")
        self.assertEqual(first.content, second.content)

    def test_editing_content_shows_straight_away(self):
        self.client.get(reverse("studio:services"))
        service = Service.objects.first()
        service.title = "Brand new service name"
        service.save()
        res = self.client.get(reverse("studio:services"))
        self.assertNotIn("X-Page-Cache", res)
        self.assertContains(res, "Brand new service name")

    def test_pages_with_forms_and_signed_in_visitors_are_never_reused(self):
        self.client.get(reverse("studio:contact"))
        self.assertNotIn("X-Page-Cache", self.client.get(reverse("studio:contact")))
        from django.contrib.auth import get_user_model
        user = get_user_model().objects.create_user("c@example.com", "c@example.com", "Very-long-pass-123")
        self.client.force_login(user)
        self.client.get(reverse("studio:about"))
        res = self.client.get(reverse("studio:about"))
        self.assertNotIn("X-Page-Cache", res)
        self.assertContains(res, "My projects")


class TemplateHelperTests(unittest.TestCase):
    def test_photo_sizes_and_text_on_colors(self):
        from .templatetags.studio_tags import img_crop, img_crop_srcset, img_srcset, img_w, on_hue
        url = "https://images.unsplash.com/photo-1?auto=format&fit=crop&w=1600&q=80"
        self.assertIn("w=640", img_w(url, 640))
        self.assertNotIn("w=1600", img_w(url, 640))
        self.assertEqual(img_w("/media/work/a.jpg", 640), "/media/work/a.jpg")
        self.assertEqual(img_srcset("/media/work/a.jpg", "400,800"), "")
        self.assertIn("800w", img_srcset(url, "400,800"))
        self.assertIn("h=600", img_crop(url, "480x600"))
        self.assertIn("320w", img_crop_srcset(url, "240x300,320x400"))
        self.assertEqual(img_crop("/media/work/a.jpg", "480x600"), "/media/work/a.jpg")
        self.assertEqual(on_hue("#3A5BFF"), "")
        self.assertEqual(on_hue("#FFC531"), "is-light")


@override_settings(PAGE_CACHE_SECONDS=60)
class SpeedTests(TestCase):
    """Things that keep the site fast on Cloudflare (see config/boot.py and studio/middleware.py)."""

    @classmethod
    def setUpTestData(cls):
        call_command("seed_studio", stdout=open("/dev/null", "w"))

    def setUp(self):
        from . import middleware
        middleware.clear()

    def test_signed_out_public_pages_can_be_kept_by_the_browser(self):
        from . import middleware
        res = self.client.get(reverse("studio:faq"))
        self.assertEqual(res["Cache-Control"], middleware.BROWSER_CACHE)
        self.assertIn("Cookie", res["Vary"])
        self.assertEqual(self.client.get(reverse("studio:faq"))["Cache-Control"], middleware.BROWSER_CACHE)
        # Pages with a form, and every page for a signed-in visitor, are always asked for again.
        self.assertNotIn("max-age", self.client.get(reverse("studio:contact")).get("Cache-Control", ""))
        from django.contrib.auth import get_user_model
        user = get_user_model().objects.create_user("c@example.com", "c@example.com", "Very-long-pass-123")
        self.client.force_login(user)
        self.assertNotIn("max-age", self.client.get(reverse("studio:faq")).get("Cache-Control", ""))

    def test_every_page_says_how_long_it_took(self):
        res = self.client.get(reverse("studio:home"))
        self.assertRegex(res["Server-Timing"], r'^app;dur=[\d.]+, copy;desc="request \d+"')

    def test_quick_read_check_gives_the_same_answer_as_django_cf(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        from studio.d1.sql import is_read_only_query as quick
        from studio.d1.sql import parsed_is_read_only as slow
        from .models import FAQ

        with CaptureQueriesContext(connection) as ctx:
            for name in ("studio:home", "studio:services", "studio:work", "studio:faq", "studio:about"):
                self.client.get(reverse(name))
            faq = FAQ.objects.create(question="Q?", answer="A.")
            FAQ.objects.filter(pk=faq.pk).update(question="Q2?")
            FAQ.objects.filter(pk=faq.pk).delete()
        sqls = [q["sql"] for q in ctx.captured_queries] + [
            'INSERT INTO "x" ("a") VALUES (?)', 'UPDATE "x" SET "a" = 1', 'DELETE FROM "x"',
            'CREATE TABLE "x" ("id" integer)', 'ALTER TABLE "x" ADD "c" int', 'DROP TABLE "x"',
            'REPLACE INTO "x" VALUES (1)', "PRAGMA table_info(x)", "(SELECT 1) UNION (SELECT 2)",
            "  \n SELECT 1", "WITH a AS (SELECT 1) SELECT * FROM a", "SAVEPOINT x", "select 1",
        ]
        self.assertGreater(len(sqls), 20)
        for sql in sqls:
            self.assertEqual(quick(sql), slow(sql), sql)

    def test_asset_version_comes_from_the_file_written_at_build_time(self):
        from pathlib import Path
        from unittest import mock
        from . import context_processors as cp

        with tempfile.TemporaryDirectory() as tmp:
            saved = Path(tmp) / "asset_version.txt"
            saved.write_text("abc123\n")
            with mock.patch.object(cp, "VERSION_FILE", saved):
                self.assertEqual(cp._asset_version(), "abc123")
            with mock.patch.object(cp, "VERSION_FILE", Path(tmp) / "missing.txt"):
                self.assertRegex(cp._asset_version(), r"^[0-9a-f]{10}$")


class BootTests(TestCase):
    def test_workers_variables_replace_the_defaults_used_in_the_snapshot(self):
        import os
        from unittest import mock
        from django.conf import settings
        from config import boot

        studio, email_backend = settings.STUDIO, settings.EMAIL_BACKEND
        try:
            with mock.patch.dict(os.environ, {"STUDIO_NAME": "Snapshot Test Studio"}):
                changed = boot.refresh_settings()
            self.assertIn("STUDIO", changed)
            self.assertEqual(settings.STUDIO["name"], "Snapshot Test Studio")
            self.assertNotIn("DATABASES", changed)
            self.assertEqual(settings.EMAIL_BACKEND, email_backend)  # unchanged values are left alone
        finally:
            boot.refresh_settings()
        self.assertEqual(settings.STUDIO, studio)

    def test_snapshot_uses_defaults_without_reading_variables(self):
        import os
        from unittest import mock
        from config import boot
        from config import settings as module
        import importlib

        try:
            with mock.patch.dict(os.environ, {boot.SNAPSHOT_FLAG: "1", "STUDIO_NAME": "Not read"}):
                importlib.reload(module)
                self.assertTrue(module.SNAPSHOT)
                self.assertEqual(module.STUDIO["name"], "Zen Edits")
        finally:
            importlib.reload(module)
        self.assertFalse(module.SNAPSHOT)


class CanonicalHostTests(TestCase):
    def test_www_goes_to_the_main_address_with_the_same_path(self):
        res = self.client.get("/pricing/?ref=ig", HTTP_HOST="www.zenedits.com")
        self.assertEqual(res.status_code, 301)
        self.assertEqual(res["Location"], "https://zenedits.com/pricing/?ref=ig")
        res = self.client.post("/contact/", {}, HTTP_HOST="www.zenedits.com")
        self.assertEqual(res.status_code, 308)

    def test_old_workers_dev_address_goes_to_the_main_address(self):
        res = self.client.get("/services/", HTTP_HOST="kromapost.smmahib.workers.dev")
        self.assertEqual(res.status_code, 301)
        self.assertEqual(res["Location"], "https://zenedits.com/services/")
        # Version previews keep working.
        res = self.client.get("/services/", HTTP_HOST="abc123-kromapost.smmahib.workers.dev")
        self.assertNotEqual(res.status_code, 301)

    def test_other_hosts_are_left_alone(self):
        self.assertEqual(self.client.get("/pricing/").status_code, 200)


class OwnerDetailsTests(TestCase):
    """Payoneer checks that the website shows the account holder's name and phone."""

    def test_owner_name_and_phone_are_on_the_site(self):
        from django.conf import settings
        for name in ("studio:home", "studio:contact", "studio:about", "studio:terms"):
            res = self.client.get(reverse(name))
            self.assertContains(res, settings.STUDIO["owner"])
        res = self.client.get(reverse("studio:contact"))
        self.assertContains(res, 'href="tel:+8801923513404"')
        self.assertContains(res, "+880 1923-513404")


class StartingPriceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_studio", stdout=open("/dev/null", "w"))

    def setUp(self):
        from . import middleware
        middleware.clear()

    def test_lowest_price_shows_in_the_hero_and_on_cards(self):
        res = self.client.get(reverse("studio:home"))
        self.assertContains(res, "<b>From $0.30</b> per photo", html=False)
        self.assertContains(res, "From $1.50 per photo")  # jewelry card

    def test_pricing_page_lists_every_row_with_only_its_starting_price(self):
        res = self.client.get(reverse("studio:pricing"))
        for text in ("Background removal", "Clipping path", "Ghost mannequin", "<small>from</small> $0.30", "You pay per photo, from $0.30"):
            self.assertContains(res, text)
        self.assertNotContains(res, "$2.50+")  # no medium or complex prices on the site

    def test_prices_follow_the_admin(self):
        from .models import ServicePrice
        ServicePrice.objects.filter(service__slug="background-removal").update(simple="0.40")
        res = self.client.get(reverse("studio:home"))
        self.assertContains(res, "<b>From $0.40</b>", html=False)

    def test_usd_filter(self):
        from decimal import Decimal
        from .templatetags.studio_tags import usd
        self.assertEqual(usd(Decimal("0.30")), "$0.30")
        self.assertEqual(usd(Decimal("2.00")), "$2")
        self.assertEqual(usd(None), "")


class SearchTests(TestCase):
    """Titles, descriptions and structured data Google reads."""

    @classmethod
    def setUpTestData(cls):
        call_command("seed_studio", stdout=open("/dev/null", "w"))

    def setUp(self):
        from . import middleware
        middleware.clear()

    def test_service_page_has_its_search_title_description_and_schema(self):
        res = self.client.get(reverse("studio:service_detail", args=["clipping-path"]))
        self.assertContains(res, "<title>Clipping Path Service: Hand-Drawn in Photoshop | Zen Edits</title>", html=False)
        self.assertContains(res, "From $0.50 per photo.")
        self.assertContains(res, '"@type": "Service"')
        self.assertContains(res, '"price": "0.50"')
        res = self.client.get(reverse("studio:service_detail", args=["background-removal"]))
        self.assertContains(res, "<title>Background Removal Service for Product Photos | Zen Edits</title>", html=False)
        self.assertContains(res, "From $0.30 per photo.")
        self.assertContains(res, "Hair, fur and see-through products")

    def test_every_page_describes_the_studio(self):
        res = self.client.get(reverse("studio:home"))
        self.assertContains(res, '"@type": "ProfessionalService"')
        self.assertContains(res, 'og:image')
        self.assertContains(res, "<h1 class=\"hero__title\">Photo editing services", html=False)

    def test_faq_page_has_faq_schema(self):
        self.assertContains(self.client.get(reverse("studio:faq")), '"@type": "FAQPage"')


class OutsourcingAndReviewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_studio", stdout=open("/dev/null", "w"))

    def test_outsourcing_page(self):
        r = self.client.get(reverse("studio:outsourcing"))
        self.assertContains(r, "<title>Photo Editing Outsourcing for Studios &amp; Agencies | Zen Edits</title>", html=False)
        self.assertContains(r, "<h1 class=\"page-hero__title\">Photo editing outsourcing for studios and agencies</h1>", html=False)
        self.assertContains(r, "White label as standard")
        self.assertContains(r, "from $0.30")
        self.assertContains(self.client.get("/"), reverse("studio:outsourcing"))
        self.assertContains(self.client.get("/sitemap.xml"), "/photo-editing-outsourcing/")

    def test_reviews_only_when_real_and_allowed(self):
        from django.core.exceptions import ValidationError

        from .models import Testimonial

        t = Testimonial.objects.create(quote="Fast and careful with our sneakers.", name="Sarah M.", role="Founder, Miller Goods", country="USA")
        self.assertNotContains(self.client.get("/"), "What clients say")
        t.is_published = True
        with self.assertRaises(ValidationError):
            t.full_clean()
        t.save()
        self.assertNotContains(self.client.get("/"), "Fast and careful")  # no permission yet
        t.permission = True
        t.save()
        home = self.client.get("/")
        self.assertContains(home, "What clients say")
        self.assertContains(home, "Fast and careful with our sneakers.")
        self.assertContains(home, "Founder, Miller Goods, USA")
        self.assertContains(self.client.get(reverse("studio:outsourcing")), "What studios and agencies say")


class IndexNowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_studio", stdout=open("/dev/null", "w"))

    def test_key_file(self):
        from django.conf import settings

        r = self.client.get(f"/{settings.INDEXNOW_KEY}.txt")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.content.decode(), settings.INDEXNOW_KEY)
        self.assertEqual(self.client.get("/" + "0" * 32 + ".txt").status_code, 404)

    def test_hq_sends_every_page_from_the_browser(self):
        import json

        from django.contrib.auth import get_user_model

        staff = get_user_model().objects.create_user("boss", "boss@example.com", "x", is_staff=True)
        self.client.force_login(staff)
        page = self.client.get(reverse("hq:home")).content.decode()
        self.assertIn("data-indexnow", page)
        data = json.loads(page.split('<script id="indexnow-data" type="application/json">')[1].split("</script>")[0])
        self.assertEqual(data["endpoint"], "https://www.bing.com/indexnow")
        self.assertIn("https://zenedits.com/photo-editing-outsourcing/", data["urls"])
        self.assertIn("https://zenedits.com/services/clipping-path/", data["urls"])

    def test_service_images_have_alt_text(self):
        page = self.client.get(reverse("studio:service_detail", args=["clipping-path"])).content.decode()
        self.assertNotIn('alt=""', page)


class SocialLinkTests(TestCase):
    def test_social_profiles_linked_and_in_schema(self):
        import json

        home = self.client.get("/").content.decode()
        for url in ("https://www.facebook.com/profile.php?id=61597518784462", "https://www.instagram.com/zeneditsretouch/", "https://www.linkedin.com/company/zen-edits/"):
            self.assertIn(f'href="{url}"', home)
        block = home.split('<script type="application/ld+json">')[1].split("</script>")[0]
        self.assertEqual(len(json.loads(block)["sameAs"]), 3)
        self.assertContains(self.client.get(reverse("studio:contact")), "Follow our work")


class SESTests(TestCase):
    def test_sends_raw_mime_with_attachments_and_bcc(self):
        import base64
        import json
        from unittest import mock

        from django.core.mail import EmailMessage
        from django.test import override_settings

        from . import ses

        with override_settings(EMAIL_BACKEND="studio.email.SESEmailBackend", AWS_SES_ACCESS_KEY_ID="AKIDTEST",
                               AWS_SES_SECRET_ACCESS_KEY="secret", AWS_SES_REGION="us-east-1", AWS_SES_CONFIGURATION_SET=""):
            with mock.patch.object(ses, "request", return_value=(200, '{"MessageId": "m-1"}')) as req:
                msg = EmailMessage("Invoice P-0001", "Thanks!", "Zen Edits <hello@zenedits.com>", ["client@example.com"],
                                   bcc=["studio@example.com"], headers={"List-Unsubscribe": "<https://zenedits.com/u/x/>"})
                msg.attach("P-0001.pdf", b"%PDF-1.4 test", "application/pdf")
                self.assertEqual(msg.send(), 1)
        method, url, headers, body = req.call_args.args
        self.assertEqual((method, url), ("POST", "https://email.us-east-1.amazonaws.com/v2/email/outbound-emails"))
        self.assertTrue(headers["Authorization"].startswith("AWS4-HMAC-SHA256 Credential=AKIDTEST/"))
        data = json.loads(body)
        self.assertEqual(data["Destination"], {"ToAddresses": ["client@example.com"], "BccAddresses": ["studio@example.com"]})
        raw = base64.b64decode(data["Content"]["Raw"]["Data"]).decode()
        self.assertIn("Subject: Invoice P-0001", raw)
        self.assertIn('filename="P-0001.pdf"', raw)
        self.assertIn("List-Unsubscribe: <https://zenedits.com/u/x/>", raw)
        self.assertNotIn("studio@example.com", raw)  # Bcc stays out of the headers

    def test_refusal_is_raised(self):
        from unittest import mock

        from django.core.mail import EmailMessage
        from django.test import override_settings

        from . import ses
        from .http import HttpError

        with override_settings(EMAIL_BACKEND="studio.email.SESEmailBackend", AWS_SES_ACCESS_KEY_ID="AKIDTEST", AWS_SES_SECRET_ACCESS_KEY="secret"):
            with mock.patch.object(ses, "request", return_value=(400, '{"message": "Email address is not verified."}')):
                with self.assertRaises(HttpError):
                    EmailMessage("Hi", "Body", "hello@zenedits.com", ["a@example.com"]).send()

    def test_marketing_comes_from_the_news_subdomain(self):
        from django.conf import settings

        self.assertEqual(settings.MARKETING_FROM_EMAIL, "Zen Edits <hello@news.zenedits.com>")


class WorkPhotoSizeTests(TestCase):
    """Our own before/after photos use the ready-made sizes in static/img/work/."""

    def test_sizes_and_files(self):
        from pathlib import Path

        from django.conf import settings

        from studio.templatetags.studio_tags import img_crop, img_crop_srcset, img_srcset, img_w

        url = "/static/img/work/mower-clipping-after.webp"
        self.assertEqual(img_w(url, 640), "/static/img/work/mower-clipping-after-w960.webp")
        self.assertEqual(img_w(url, 1600), url)
        self.assertEqual(img_crop(url, "480x600"), "/static/img/work/mower-clipping-after-c480x600.webp")
        self.assertIn("-w480.webp 480w", img_srcset(url, "480,720,960,1280"))
        self.assertIn("-c240x300.webp 240w", img_crop_srcset(url, "240x300,320x400,480x600"))
        # Every size the filters can ask for exists for every photo.
        folder = Path(settings.STATICFILES_DIRS[0]) / "img" / "work"
        for full in folder.glob("*-before.webp"):
            for twin in (full, full.with_name(full.name.replace("-before", "-after"))):
                for suffix in ("", "-w480", "-w960", "-c240x300", "-c480x600"):
                    self.assertTrue(twin.with_name(twin.stem + suffix + ".webp").exists(), twin.stem + suffix)
        # Other links are left alone.
        self.assertEqual(img_w("/media/work/x.jpg", 640), "/media/work/x.jpg")


class AuditTests(TestCase):
    @override_settings(MEDIA_ROOT=tempfile.mkdtemp())
    def test_only_the_sites_own_pictures_are_public(self):
        from django.contrib.auth import get_user_model
        from django.core.files.base import ContentFile
        from django.core.files.storage import default_storage

        for name in ("services/a.jpg", "mail/12/invoice.pdf", "trials/2026/12/x.jpg", "portal/1/abc/y.jpg"):
            default_storage.save(name, ContentFile(b"data"))
        self.assertEqual(self.client.get("/media/services/a.jpg").status_code, 200)
        for name in ("mail/12/invoice.pdf", "trials/2026/12/x.jpg", "portal/1/abc/y.jpg"):
            self.assertEqual(self.client.get(f"/media/{name}").status_code, 404, name)
        staff = get_user_model().objects.create_user("boss", "boss@example.com", "x", is_staff=True)
        self.client.force_login(staff)
        self.assertEqual(self.client.get("/media/mail/12/invoice.pdf").status_code, 200)

    def test_robots_on_the_contact_form_get_nowhere(self):
        from .models import ContactMessage

        form = {"name": "Bot", "email": "bot@example.com", "message": "Cheap pills"}
        self.client.post(reverse("studio:contact"), form)  # no stamp: sent without the page
        self.client.post(reverse("studio:contact"), {**form, **human_stamp(0)})  # too fast
        self.client.post(reverse("studio:contact"), {**form, **human_stamp(), "nickname": "x"})  # filled the hidden field
        self.assertFalse(ContactMessage.objects.exists())
        self.assertEqual(len(mail.outbox), 0)
        res = self.client.post(reverse("studio:contact"), {**form, "name": "Ben", **human_stamp()})
        self.assertRedirects(res, reverse("studio:contact_thanks"))
        page = self.client.get(reverse("studio:contact"))
        self.assertContains(page, 'class="hp-wrap"')


class SeoPageTests(TestCase):
    """The landing pages, guides and the extra text on service pages."""

    @classmethod
    def setUpTestData(cls):
        call_command("seed_studio", stdout=open("/dev/null", "w"))

    def setUp(self):
        from . import middleware
        middleware.clear()

    def schema_types(self, res):
        import json
        import re

        types = []
        for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', res.content.decode(), re.S):
            data = json.loads(block)  # every block must be valid JSON
            types.append(data.get("@type"))
        return types

    def test_landing_pages(self):
        for name, title in (("product_photo_editing", "Product Photo Editing Service for E-commerce"),
                            ("clothing_photo_editing", "Clothing Photo Editing for Fashion Brands")):
            with self.subTest(page=name):
                res = self.client.get(reverse(f"studio:{name}"))
                self.assertContains(res, f"<title>{title} | Zen Edits</title>", html=False)
                self.assertEqual(self.schema_types(res).count("FAQPage"), 1)
                self.assertIn("BreadcrumbList", self.schema_types(res))

    def test_guides(self):
        from .content import GUIDES

        index = self.client.get(reverse("studio:guides"))
        for guide in GUIDES:
            with self.subTest(guide=guide["slug"]):
                self.assertContains(index, reverse("studio:guide_detail", args=[guide["slug"]]))
                res = self.client.get(reverse("studio:guide_detail", args=[guide["slug"]]))
                self.assertContains(res, f"<title>{guide['seo_title']} | Zen Edits</title>", html=False)
                self.assertLessEqual(len(guide["description"]), 160)
                types = self.schema_types(res)
                self.assertIn("Article", types)
                self.assertIn("BreadcrumbList", types)
        self.assertEqual(self.client.get("/guides/no-such-guide/").status_code, 404)

    def test_every_service_has_its_extra_text_and_questions(self):
        from .content import SERVICE_FAQS
        from .models import Service

        for service in Service.objects.filter(is_active=True):
            with self.subTest(service=service.slug):
                res = self.client.get(service.get_absolute_url())
                self.assertIn(service.slug, SERVICE_FAQS)
                self.assertIn("FAQPage", self.schema_types(res))
                self.assertContains(res, 'class="longform"')

    def test_new_pages_are_in_the_sitemap_and_linked(self):
        sitemap = self.client.get("/sitemap.xml").content.decode()
        for path in ("/product-photo-editing/", "/clothing-photo-editing/", "/guides/",
                     "/guides/amazon-product-image-requirements/", "/services/background-removal/"):
            self.assertIn(path, sitemap)
        home = self.client.get(reverse("studio:home"))
        self.assertContains(home, 'href="/guides/"')
        self.assertContains(home, 'href="/product-photo-editing/"')

    def test_account_pages_ask_not_to_be_indexed(self):
        self.assertContains(self.client.get(reverse("portal:login")), '<meta name="robots" content="noindex, follow">', html=False)
        self.assertContains(self.client.get(reverse("portal:signup")), '<meta name="robots" content="noindex, follow">', html=False)
        robots = self.client.get("/robots.txt").content.decode()
        self.assertNotIn("Disallow: /account/", robots)
        self.assertNotIn('"href_matches":"/*"', self.client.get(reverse("studio:home")).content.decode())

    def test_internal_links_on_new_pages_work(self):
        import re

        from .content import GUIDES

        pages = ["/product-photo-editing/", "/clothing-photo-editing/", "/guides/"]
        pages += [reverse("studio:guide_detail", args=[g["slug"]]) for g in GUIDES]
        pages += ["/services/clipping-path/", "/services/background-removal/", "/services/ghost-mannequin/"]
        seen = set()
        for page in pages:
            body = self.client.get(page).content.decode()
            for href in re.findall(r'href="(/[^"#?]*)', body):
                if href in seen or href.startswith(("/static/", "/media/", "/account/google")):
                    continue
                seen.add(href)
                with self.subTest(link=href, page=page):
                    self.assertIn(self.client.get(href).status_code, (200, 302), href)
