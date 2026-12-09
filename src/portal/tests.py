import base64
import json
import shutil
import tempfile
import time
from datetime import datetime, timezone
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from hq.models import Contact
from studio import r2

from .models import Attachment, Project

User = get_user_model()
MEDIA = tempfile.mkdtemp()


def make_client(email="anna@studio.com", password="Very-long-pass-123"):
    return User.objects.create_user(username=email, email=email, password=password, first_name="Anna")


@override_settings(MEDIA_ROOT=MEDIA, R2_ACCESS_KEY_ID="", R2_SECRET_ACCESS_KEY="", STUDIO={
    "name": "Kroma Post", "email": "studio@example.com", "whatsapp": "", "location": "Savar", "legal_entity": "Edumi", "site_url": "",
})
class PortalTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def test_signup_creates_account_and_contact(self):
        r = self.client.post(reverse("portal:signup"), {
            "name": "Anna Berg", "email": "Anna@Studio.com", "company": "Berg", "password": "Very-long-pass-123", "news": "on",
        })
        self.assertRedirects(r, reverse("portal:home"))
        user = User.objects.get(username="anna@studio.com")
        self.assertEqual(user.client_profile.company, "Berg")
        self.assertTrue(Contact.objects.get(email="anna@studio.com").subscribed)

    def test_login_with_email(self):
        make_client()
        r = self.client.post(reverse("portal:login"), {"username": "ANNA@studio.com", "password": "Very-long-pass-123"})
        self.assertRedirects(r, reverse("portal:home"))

    def test_staff_login_goes_to_hq(self):
        User.objects.create_user("masteradmin", "boss@example.com", "Very-long-pass-123", is_staff=True)
        r = self.client.post(reverse("portal:login"), {"username": "boss@example.com", "password": "Very-long-pass-123"})
        self.assertRedirects(r, reverse("hq:home"), fetch_redirect_response=False)

    def start_project(self):
        user = make_client()
        self.client.force_login(user)
        r = self.client.post(reverse("portal:new_project"), {"title": "Spring shoes", "message": "120 shoes on white"})
        project = Project.objects.get()
        self.assertRedirects(r, project.get_absolute_url())
        return user, project

    def test_chat_and_notifications(self):
        user, project = self.start_project()
        self.assertEqual(project.messages.count(), 1)
        self.assertEqual(mail.outbox[-1].to, ["studio@example.com"])
        # Staff reply shows up when the client polls.
        staff = User.objects.create_user("boss", "boss@example.com", "x", is_staff=True)
        self.client.force_login(staff)
        r = self.client.post(reverse("portal:thread", args=[project.pk]), {"body": "On it!", "after": 0})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(mail.outbox[-1].to, ["anna@studio.com"])
        project.refresh_from_db()
        self.assertEqual(project.status, Project.Status.IN_PROGRESS)
        self.client.force_login(user)
        data = self.client.get(reverse("portal:thread", args=[project.pk]), {"after": project.messages.first().pk}).json()
        self.assertIn("On it!", data["html"])

    def test_other_clients_cannot_see_a_project(self):
        _, project = self.start_project()
        self.client.force_login(make_client("eve@example.com"))
        self.assertEqual(self.client.get(project.get_absolute_url()).status_code, 404)
        self.assertEqual(self.client.get(reverse("portal:thread", args=[project.pk])).status_code, 404)

    def test_file_upload_keeps_bytes_exactly(self):
        user, project = self.start_project()
        original = bytes(range(256)) * 400  # stand-in for a raw photo
        start = self.client.post(
            reverse("portal:file_start", args=[project.pk]),
            json.dumps({"name": "Shoot 01.tif", "size": len(original), "type": "image/tiff"}),
            content_type="application/json",
        ).json()
        self.assertEqual(start["upload"]["method"], "POST")
        up = self.client.post(start["upload"]["url"], {"file": SimpleUploadedFile("Shoot 01.tif", original)})
        self.assertEqual(up.status_code, 200)
        self.client.post(start["done_url"])
        r = self.client.post(reverse("portal:thread", args=[project.pk]), {"body": "", "files": [start["id"]]})
        self.assertEqual(r.status_code, 200)
        att = Attachment.objects.get(pk=start["id"])
        self.assertIsNotNone(att.message_id)
        download = self.client.get(att.get_download_url())
        self.assertEqual(b"".join(download.streaming_content), original)
        self.assertIn("Shoot 01.tif", download["Content-Disposition"])
        # Someone else can't download it.
        self.client.force_login(make_client("eve@example.com"))
        self.assertEqual(self.client.get(att.get_download_url()).status_code, 404)

    def test_direct_upload_to_r2_when_configured(self):
        _, project = self.start_project()
        with override_settings(R2_ACCOUNT_ID="acc", R2_ACCESS_KEY_ID="AK", R2_SECRET_ACCESS_KEY="SK", R2_BUCKET="b"):
            start = self.client.post(
                reverse("portal:file_start", args=[project.pk]),
                json.dumps({"name": "big.psd", "size": 3 * 1024 ** 3}), content_type="application/json",
            ).json()
            self.assertEqual(start["upload"]["method"], "PUT")
            self.assertTrue(start["upload"]["url"].startswith("https://acc.r2.cloudflarestorage.com/b/portal/"))

    def test_oversized_file_is_refused(self):
        _, project = self.start_project()
        r = self.client.post(
            reverse("portal:file_start", args=[project.pk]),
            json.dumps({"name": "huge.tif", "size": 10 ** 12}), content_type="application/json",
        )
        self.assertEqual(r.status_code, 400)


class R2SigningTests(TestCase):
    def test_matches_aws_signature_v4(self):
        # Same URL as boto3's generate_presigned_url for these inputs.
        url = r2.presign(
            "PUT", "media/portal/1/abc/photo 01.tif", 3600,
            now=datetime(2026, 12, 8, 10, 0, 0, tzinfo=timezone.utc),
            account_id="acc123", access_key="AKIDEXAMPLE",
            secret_key="wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY", bucket="kromapost-media",
        )
        self.assertTrue(url.endswith("X-Amz-Signature=c123034bb2c338cd942b5078850599c485453c03dd83a4fd55d6c58ce140b7ef"))

    def test_download_name_keeps_unicode(self):
        self.assertIn("filename*=UTF-8''Fotograf%C4%B1.tif", r2.download_disposition("Fotografı.tif"))


def id_token(claims):
    body = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    return f"x.{body}.sig"


@override_settings(GOOGLE_CLIENT_ID="cid.apps.googleusercontent.com", GOOGLE_CLIENT_SECRET="secret")
class GoogleTests(TestCase):
    def claims(self, **extra):
        return {"iss": "https://accounts.google.com", "aud": "cid.apps.googleusercontent.com", "exp": time.time() + 300,
                "sub": "1234", "email": "Anna@Gmail.com", "email_verified": True, "given_name": "Anna", "name": "Anna Berg", **extra}

    def sign_in(self, claims):
        r = self.client.get(reverse("portal:google_start"))
        self.assertTrue(r["Location"].startswith("https://accounts.google.com/"))
        state = self.client.session["google_state"]
        with mock.patch("portal.google.post_form", return_value={"id_token": id_token(claims)}):
            return self.client.get(reverse("portal:google_callback"), {"state": state, "code": "abc"})

    def test_new_google_user(self):
        r = self.sign_in(self.claims())
        self.assertRedirects(r, reverse("portal:home"))
        user = User.objects.get(username="anna@gmail.com")
        self.assertEqual(user.client_profile.google_sub, "1234")
        self.assertFalse(user.has_usable_password())

    def test_links_existing_email_account(self):
        user = make_client("anna@gmail.com")
        self.sign_in(self.claims())
        user.refresh_from_db()
        self.assertEqual(user.client_profile.google_sub, "1234")
        self.assertEqual(User.objects.count(), 1)

    def test_rejects_unverified_or_wrong_audience(self):
        self.sign_in(self.claims(email_verified=False))
        self.assertFalse(User.objects.exists())
        self.sign_in(self.claims(aud="someone-else"))
        self.assertFalse(User.objects.exists())

    def test_bad_state_is_refused(self):
        self.client.get(reverse("portal:google_start"))
        with mock.patch("portal.google.post_form") as post:
            self.client.get(reverse("portal:google_callback"), {"state": "wrong", "code": "abc"})
            post.assert_not_called()


@override_settings(MEDIA_ROOT=MEDIA, R2_ACCESS_KEY_ID="", R2_SECRET_ACCESS_KEY="")
class QuoteAndPaymentTests(TestCase):
    def setUp(self):
        self.client_user = make_client()
        self.staff = User.objects.create_user("boss", "boss@example.com", "x", is_staff=True)
        self.project = Project.objects.create(client=self.client_user, title="Free test: shoes", is_free_test=True)

    def upload(self, user, name, lock=False):
        self.client.force_login(user)
        start = self.client.post(reverse("portal:file_start", args=[self.project.pk]),
                                 json.dumps({"name": name, "size": 4}), content_type="application/json")
        if start.status_code != 200:
            return start
        data = start.json()
        self.client.post(data["upload"]["url"], {"file": SimpleUploadedFile(name, b"abcd")})
        done = self.client.post(data["done_url"])
        if done.status_code != 200:
            return done
        return self.client.post(reverse("portal:thread", args=[self.project.pk]),
                                {"files": [data["id"]], **({"lock": "1"} if lock else {})})

    def test_quote_approval_lifts_free_test_limit(self):
        self.assertEqual(self.upload(self.client_user, "one.jpg").status_code, 200)
        self.assertEqual(self.upload(self.client_user, "two.jpg").status_code, 400)
        # Only staff can send a quote.
        self.client.force_login(self.client_user)
        url = reverse("portal:quote_create", args=[self.project.pk])
        self.assertEqual(self.client.post(url, {"photos": 10, "price": "1.50"}).status_code, 404)
        self.client.force_login(self.staff)
        r = self.client.post(url, {"photos": 120, "price": "0.99", "extras": "10", "extras_note": "Rush"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("Waiting for the client to approve", r.json()["html"])
        from .models import Quote
        quote = Quote.objects.get()
        self.assertEqual(quote.total_cents, 120 * 99 + 1000)
        self.assertEqual(quote.total, "$128.80")
        # Someone else can't approve it.
        self.client.force_login(make_client("eve@example.com"))
        self.assertEqual(self.client.post(reverse("portal:quote_approve", args=[quote.pk])).status_code, 404)
        # The client approves, and can then send more photos.
        self.client.force_login(self.client_user)
        page = self.client.get(self.project.get_absolute_url())
        self.assertContains(page, "Approve quote")
        r = self.client.post(reverse("portal:quote_approve", args=[quote.pk]))
        self.assertEqual(r.status_code, 200)
        quote.refresh_from_db()
        self.assertEqual(quote.status, Quote.Status.APPROVED)
        self.assertIn("approved", r.json()["html"])
        self.assertEqual(self.upload(self.client_user, "two.jpg").status_code, 200)
        # A new quote replaces an open one.
        self.client.force_login(self.staff)
        self.client.post(url, {"photos": 5, "price": "2"})
        self.client.post(url, {"photos": 6, "price": "2"})
        self.assertEqual(Quote.objects.filter(status=Quote.Status.SENT).count(), 1)
        self.assertEqual(Quote.objects.filter(status=Quote.Status.REPLACED).count(), 1)

    def test_final_files_unlock_after_payment(self):
        self.upload(self.staff, "preview.jpg")
        self.upload(self.staff, "final.tif", lock=True)
        preview = Attachment.objects.get(name="preview.jpg")
        final = Attachment.objects.get(name="final.tif")
        self.assertFalse(preview.is_final)
        self.assertTrue(final.is_final)
        self.project.refresh_from_db()
        self.assertEqual(self.project.status, Project.Status.DELIVERED)
        self.client.force_login(self.client_user)
        self.assertEqual(self.client.get(preview.get_download_url()).status_code, 200)
        locked = self.client.get(final.get_download_url())
        self.assertRedirects(locked, self.project.get_absolute_url(), fetch_redirect_response=False)
        self.assertContains(self.client.get(self.project.get_absolute_url()), "unlocks after payment")
        # Staff marks it paid.
        self.client.force_login(self.staff)
        self.client.post(reverse("portal:mark_paid", args=[self.project.pk]), {"paid": "1"})
        self.client.force_login(self.client_user)
        self.assertEqual(b"".join(self.client.get(final.get_download_url()).streaming_content), b"abcd")
        self.assertTrue(self.project.messages.filter(kind="event", body__startswith="Payment received").exists())

    def test_hq_chat_pages(self):
        self.client.force_login(self.staff)
        self.assertContains(self.client.get(reverse("hq:inbox")), "Pick a conversation")
        page = self.client.get(reverse("hq:project", args=[self.project.pk]))
        self.assertContains(page, "Send a quote")
        self.assertContains(page, "Free test: shoes")
        self.assertEqual(self.client.get(reverse("hq:inbox") + "?show=free&q=shoes").status_code, 200)
