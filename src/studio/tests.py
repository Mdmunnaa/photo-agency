import hashlib
import shutil
import tempfile
import unittest

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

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

    def test_free_test_needs_an_account(self):
        res = self.client.get(reverse("studio:free_test") + "?service=clipping-path")
        self.assertContains(res, "Create a free account")
        self.assertContains(res, "next=/free-test/%3Fservice%3Dclipping-path")

    def test_free_test_is_one_project_per_account(self):
        import json

        from django.contrib.auth import get_user_model
        from portal.models import Project

        user = get_user_model().objects.create_user("ana@example.com", "ana@example.com", "Very-long-pass-123")
        self.client.force_login(user)
        res = self.client.post(reverse("studio:free_test"), {"volume": "once", "notes": "White background please"})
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
        self.assertEqual(Service.objects.count(), 6)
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
            "name": "Ben", "email": "ben@example.com", "subject": "Monthly plan", "message": "Hi there",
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
