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
from studio.limits import human_stamp

from .models import Attachment, Project

User = get_user_model()
MEDIA = tempfile.mkdtemp()


def make_client(email="anna@studio.com", password="Very-long-pass-123"):
    return User.objects.create_user(username=email, email=email, password=password, first_name="Anna")


@override_settings(MEDIA_ROOT=MEDIA, R2_ACCESS_KEY_ID="", R2_SECRET_ACCESS_KEY="", STUDIO={
    "name": "Zen Edits", "email": "studio@example.com", "whatsapp": "", "location": "Savar", "legal_entity": "Edumi", "site_url": "",
})
class PortalTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def test_signup_creates_account_and_contact(self):
        r = self.client.post(reverse("portal:signup"), {
            "name": "Anna Berg", "email": "Anna@Studio.com", "company": "Berg", "password": "Very-long-pass-123", "news": "on",
            **human_stamp(),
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

    def upload(self, user, name, lock=False, choice=None):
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
                                {"files": [data["id"]], **({"lock": "1"} if lock else {}), **({"lock": choice} if choice is not None else {})})

    def test_studio_files_lock_by_themselves_once_a_quote_is_approved(self):
        from .models import Quote

        hq = reverse("hq:project", args=[self.project.pk])
        # The free sample, before any quote: open for the client.
        self.upload(self.staff, "sample.jpg")
        self.assertFalse(Attachment.objects.get(name="sample.jpg").is_final)
        self.assertContains(self.client.get(hq), 'data-auto-lock="0"')
        Quote.objects.create(project=self.project, photos=10, price_cents=100, total_cents=1000, status="approved")
        self.assertContains(self.client.get(hq), 'data-auto-lock="1"')
        # After approval, unpaid: locked unless the studio says otherwise.
        self.upload(self.staff, "final.jpg")
        self.upload(self.staff, "preview.jpg", choice="0")
        self.assertTrue(Attachment.objects.get(name="final.jpg").is_final)
        self.assertFalse(Attachment.objects.get(name="preview.jpg").is_final)
        # A client's own files are never locked.
        self.upload(self.client_user, "more.jpg", choice="1")
        self.assertFalse(Attachment.objects.get(name="more.jpg").is_final)
        # The staff chat shows which pictures are locked; paid in full, nothing new is locked.
        self.client.force_login(self.staff)
        self.client.post(reverse("portal:mark_paid", args=[self.project.pk]), {"paid": "1"})
        self.upload(self.staff, "after.jpg")
        self.assertFalse(Attachment.objects.get(name="after.jpg").is_final)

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

    def test_phone_chat_parts(self):
        """One "+" menu for HQ tools, a details drawer with a close button, and the short progress line."""
        self.client.force_login(self.staff)
        page = self.client.get(reverse("hq:project", args=[self.project.pk])).content.decode()
        for text in ("data-tools-btn", "data-pick-files", "data-pick-finals", "data-open-quote", "data-open-pay", "data-lock-chip", "data-details-close", "is-chat-open"):
            self.assertIn(text, page)
        self.assertNotIn("Lock attached files", page)
        self.assertIn("Next: Free photo (step 1 of", page)
        self.client.force_login(self.client_user)
        page = self.client.get(self.project.get_absolute_url()).content.decode()
        self.assertIn("project-head__back", page)
        self.assertIn('data-details-toggle aria-controls="details"', page)
        self.assertIn("Choose your photo", page)
        self.assertNotIn("data-tools-btn", page)

    def test_step_now(self):
        from portal.templatetags.portal_tags import step_now
        self.assertEqual(step_now([("Request", "done"), ("Quote approved", "current"), ("Paid", "todo")]), "Next: Quote approved (step 2 of 3)")
        self.assertEqual(step_now([("Request", "done"), ("Paid", "done")]), "All done")
        self.assertEqual(step_now([]), "")


@override_settings(MEDIA_ROOT=MEDIA, R2_ACCESS_KEY_ID="", R2_SECRET_ACCESS_KEY="", STUDIO={
    "name": "Zen Edits", "email": "studio@example.com", "whatsapp": "", "location": "Savar", "legal_entity": "Edumi", "site_url": "",
})
class AdvancePaymentTests(TestCase):
    def setUp(self):
        from .models import PaymentSettings

        self.client_user = make_client()
        self.staff = User.objects.create_user("boss", "boss@example.com", "x", is_staff=True)
        self.project = Project.objects.create(client=self.client_user, title="Spring catalog")
        PaymentSettings.objects.create(pk=1, card_link="https://pay.example.com/kroma",
                                       bank_details="Account name: Edumi\nSWIFT: TESTBDDH", default_advance=50)

    def post(self, user, name, args, data=None):
        self.client.force_login(user)
        return self.client.post(reverse(name, args=args), data or {})

    def test_advance_then_balance_unlocks_final_files(self):
        from .models import Payment, Quote

        # Staff send a quote that asks for half up front.
        r = self.post(self.staff, "portal:quote_create", [self.project.pk], {"photos": 100, "price": "1.00", "advance": "50"})
        self.assertEqual(r.status_code, 200)
        quote = Quote.objects.get()
        self.assertEqual(quote.advance_percent, 50)
        self.assertEqual(quote.advance, "$50.00")
        self.client.force_login(self.client_user)
        self.assertContains(self.client.get(self.project.get_absolute_url()), "50% advance ($50.00)")

        # Approving it asks for the advance at once, by email too.
        mail.outbox.clear()
        r = self.post(self.client_user, "portal:quote_approve", [quote.pk])
        self.assertEqual(r.status_code, 200)
        advance = Payment.objects.get()
        self.assertEqual((advance.kind, advance.amount_cents, advance.status), ("advance", 5000, "requested"))
        self.assertIn("Pay by card or PayPal", r.json()["html"])
        self.assertIn("https://pay.example.com/kroma", r.json()["html"])
        self.assertIn("SWIFT: TESTBDDH", r.json()["html"])
        self.assertTrue(any(m.subject.startswith("Payment request for Spring catalog: $50.00") for m in mail.outbox))
        self.assertIn("Advance paid", r.json()["tracker_html"])

        # Nobody else can report it, and staff can't report for the client.
        self.assertEqual(self.post(make_client("eve@example.com"), "portal:payment_report", [advance.pk], {"method": "card"}).status_code, 404)
        self.assertEqual(self.post(self.staff, "portal:payment_report", [advance.pk], {"method": "card"}).status_code, 404)
        # Clients can't confirm their own payment.
        self.assertEqual(self.post(self.client_user, "portal:payment_confirm", [advance.pk]).status_code, 404)

        # The client says it's paid; the studio gets an email.
        mail.outbox.clear()
        r = self.post(self.client_user, "portal:payment_report", [advance.pk], {"method": "bank", "reference": "TT-778"})
        self.assertEqual(r.status_code, 200)
        advance.refresh_from_db()
        self.assertEqual((advance.status, advance.method, advance.reference), ("reported", "bank", "TT-778"))
        self.assertEqual(mail.outbox[-1].to, ["studio@example.com"])
        self.assertIn("TT-778", mail.outbox[-1].subject)
        self.client.force_login(self.staff)
        self.assertContains(self.client.get(reverse("hq:payments") + "?show=reported"), "TT-778")

        # Staff confirm it: the advance is in, the final files stay locked.
        r = self.post(self.staff, "portal:payment_confirm", [advance.pk])
        self.assertEqual(r.status_code, 200)
        self.project.refresh_from_db()
        self.assertIsNone(self.project.paid_at)
        self.assertTrue(self.project.messages.filter(kind="event", body__startswith="Advance of $50.00 received").exists())
        self.assertEqual(self.project.money_summary()["due"], 5000)
        # It can't be confirmed twice.
        self.assertEqual(self.post(self.staff, "portal:payment_confirm", [advance.pk]).status_code, 400)

        # Work is delivered, locked, and staff ask for the balance.
        self.client.force_login(self.staff)
        start = self.client.post(reverse("portal:file_start", args=[self.project.pk]),
                                 json.dumps({"name": "final.tif", "size": 4}), content_type="application/json").json()
        self.client.post(start["upload"]["url"], {"file": SimpleUploadedFile("final.tif", b"abcd")})
        self.client.post(start["done_url"])
        self.client.post(reverse("portal:thread", args=[self.project.pk]), {"files": [start["id"]], "lock": "1"})
        final = Attachment.objects.get(name="final.tif")
        r = self.post(self.staff, "portal:payment_create", [self.project.pk],
                      {"amount": "50", "kind": "balance", "note": "Balance for Q-0001"})
        self.assertEqual(r.status_code, 200)
        balance = Payment.objects.get(kind="balance")
        self.assertEqual(balance.amount_cents, 5000)
        self.client.force_login(self.client_user)
        self.assertEqual(self.client.get(final.get_download_url()).status_code, 302)

        # Paid in full: the final files unlock by themselves.
        self.post(self.client_user, "portal:payment_report", [balance.pk], {"method": "card"})
        r = self.post(self.staff, "portal:payment_confirm", [balance.pk])
        self.project.refresh_from_db()
        self.assertIsNotNone(self.project.paid_at)
        self.assertIn("Paid in full", r.json()["html"])
        self.client.force_login(self.client_user)
        self.assertEqual(b"".join(self.client.get(final.get_download_url()).streaming_content), b"abcd")

    def test_payment_request_is_checked(self):
        from .models import Payment

        url = reverse("portal:payment_create", args=[self.project.pk])
        self.client.force_login(self.client_user)
        self.assertEqual(self.client.post(url, {"amount": "10", "kind": "full"}).status_code, 404)
        self.client.force_login(self.staff)
        self.assertEqual(self.client.post(url, {"amount": "", "kind": "full"}).status_code, 400)
        r = self.client.post(url, {"amount": "10", "kind": "full", "pay_link": "http://insecure.example.com"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("https://", r.json()["error"])
        r = self.client.post(url, {"amount": "12.50", "kind": "full", "pay_link": "https://payoneer.example.com/req/1"})
        self.assertEqual(r.status_code, 200)
        pay = Payment.objects.get()
        # Its own link wins over the saved one.
        self.client.force_login(self.client_user)
        self.assertContains(self.client.get(self.project.get_absolute_url()), "https://payoneer.example.com/req/1")
        # Cancelled requests can't be reported as paid.
        self.client.force_login(self.staff)
        self.client.post(reverse("portal:payment_cancel", args=[pay.pk]))
        r = self.post(self.client_user, "portal:payment_report", [pay.pk], {"method": "card"})
        self.assertEqual(r.status_code, 400)
        # Without a quote, a confirmed full payment unlocks the files.
        other = Payment.objects.create(project=self.project, kind="full", amount_cents=1000)
        self.post(self.staff, "portal:payment_confirm", [other.pk], {"next": reverse("hq:payments")})
        self.project.refresh_from_db()
        self.assertIsNotNone(self.project.paid_at)

    def test_hq_payment_pages(self):
        from .models import PaymentSettings

        self.client.force_login(self.client_user)
        self.assertEqual(self.client.get(reverse("hq:payments")).status_code, 302)
        self.client.force_login(self.staff)
        for show in ["open", "reported", "confirmed", "all"]:
            self.assertEqual(self.client.get(reverse("hq:payments"), {"show": show}).status_code, 200)
        r = self.client.post(reverse("hq:payment_settings"), {
            "card_link": "https://pay.example.com/new", "bank_details": "Account name: Edumi", "instructions": "", "default_advance": "25",
        })
        self.assertRedirects(r, reverse("hq:payments"))
        saved = PaymentSettings.load()
        self.assertEqual((saved.card_link, saved.default_advance), ("https://pay.example.com/new", 25))
        self.assertEqual(self.client.post(reverse("hq:payment_settings"), {"card_link": "http://x.com", "default_advance": "0"}).status_code, 200)


@override_settings(MEDIA_ROOT=MEDIA, R2_ACCESS_KEY_ID="", R2_SECRET_ACCESS_KEY="")
class ChatSpeedTests(TestCase):
    def setUp(self):
        self.client_user = make_client()
        self.staff = User.objects.create_user("boss", "boss@example.com", "x", is_staff=True)
        self.project = Project.objects.create(client=self.client_user, title="Spring catalog")

    def test_poll_without_changes_skips_the_messages(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        from .models import Message
        from .views import record_message

        msg = Message.objects.create(project=self.project, sender=self.staff, from_staff=True, body="Hello")
        record_message(self.project, msg)
        self.client.force_login(self.client_user)
        url = reverse("portal:thread", args=[self.project.pk])
        first = self.client.get(url, {"after": 0}).json()
        self.assertIn("Hello", first["html"])
        with CaptureQueriesContext(connection) as quiet:
            again = self.client.get(url, {"after": first["last_id"], "stamp": first["stamp"]}).json()
        self.assertNotIn("html", again)
        self.assertFalse(any("portal_message" in q["sql"] for q in quiet.captured_queries))
        # A new message changes the stamp, so the next poll picks it up.
        msg = Message.objects.create(project=self.project, sender=self.staff, from_staff=True, body="Second")
        record_message(self.project, msg)
        newer = self.client.get(url, {"after": first["last_id"], "stamp": first["stamp"]}).json()
        self.assertIn("Second", newer["html"])
        self.assertEqual(newer["from_other"], 1)

    def test_long_chats_load_in_pages(self):
        from .models import Message
        from .views import PAGE

        for i in range(PAGE + 7):
            Message.objects.create(project=self.project, sender=self.client_user, body=f"Message number {i}")
        self.client.force_login(self.client_user)
        page = self.client.get(self.project.get_absolute_url())
        self.assertContains(page, "Show earlier messages")
        self.assertNotContains(page, "Message number 6<")
        self.assertContains(page, f"Message number {PAGE + 6}")
        first = page.context["thread"][0].pk
        older = self.client.get(reverse("portal:thread", args=[self.project.pk]), {"before": first}).json()
        self.assertFalse(older["more"])
        self.assertIn("Message number 0", older["html"])
        self.assertIn("Message number 6<", older["html"])

    def test_photo_preview_is_stored_next_to_the_original(self):
        self.client.force_login(self.client_user)
        start = self.client.post(reverse("portal:file_start", args=[self.project.pk]),
                                 json.dumps({"name": "big.png", "size": 4, "thumb": "jpg"}), content_type="application/json").json()
        self.assertIn("thumb_upload", start)
        # Only real JPEG or WebP previews are kept.
        bad = self.client.post(start["thumb_upload"]["url"], {"thumb": SimpleUploadedFile("t.jpg", b"<html>")})
        self.assertEqual(bad.status_code, 400)
        jpeg = b"\xff\xd8\xff\xe0" + b"0" * 64
        self.assertEqual(self.client.post(start["thumb_upload"]["url"], {"thumb": SimpleUploadedFile("t.jpg", jpeg)}).status_code, 200)
        self.client.post(start["upload"]["url"], {"file": SimpleUploadedFile("big.png", b"abcd")})
        self.client.post(start["done_url"])
        r = self.client.post(reverse("portal:thread", args=[self.project.pk]), {"files": [start["id"]]})
        att = Attachment.objects.get()
        self.assertTrue(att.thumb_key.endswith(".thumb.jpg"))
        self.assertIn(reverse("portal:thumb", args=[att.pk]), r.json()["html"])
        preview = self.client.get(reverse("portal:thumb", args=[att.pk]))
        self.assertEqual(preview["Content-Type"], "image/jpeg")
        self.assertEqual(b"".join(preview.streaming_content), jpeg)
        self.assertIn("max-age", preview["Cache-Control"])
        # The original is untouched.
        self.assertEqual(b"".join(self.client.get(att.get_download_url()).streaming_content), b"abcd")
        # Other clients can't see it.
        self.client.force_login(make_client("eve@example.com"))
        self.assertEqual(self.client.get(reverse("portal:thumb", args=[att.pk])).status_code, 404)

    def test_hq_conversation_list_refresh(self):
        self.client.force_login(self.staff)
        r = self.client.get(reverse("hq:convos"), {"show": "open", "active": str(self.project.pk)})
        self.assertEqual(r.status_code, 200)
        self.assertIn("Spring catalog", r.json()["html"])
        self.assertIn("is-active", r.json()["html"])
        self.client.force_login(self.client_user)
        self.assertEqual(self.client.get(reverse("hq:convos")).status_code, 302)



@override_settings(MEDIA_ROOT=MEDIA, R2_ACCESS_KEY_ID="", R2_SECRET_ACCESS_KEY="", STUDIO={
    "name": "Zen Edits", "email": "studio@example.com", "whatsapp": "", "location": "Savar, Dhaka, Bangladesh",
    "legal_entity": "Edumi", "site_url": "https://zenedits.com",
})
class InvoicePdfTests(TestCase):
    def setUp(self):
        from .models import PaymentSettings, Quote

        self.client_user = make_client()
        self.client_user.first_name, self.client_user.last_name = "Zoë", "Müller"
        self.client_user.save()
        self.staff = User.objects.create_user("boss", "boss@example.com", "x", is_staff=True)
        self.project = Project.objects.create(client=self.client_user, title="Spring catalog")
        PaymentSettings.objects.create(pk=1, card_link="https://pay.example.com/kroma", bank_details="Account name: Edumi\nSWIFT: TESTBDDH",
                                       invoice_details="Edumi\nHemayetpur, Savar")
        self.quote = Quote.objects.create(project=self.project, created_by=self.staff, photos=100, price_cents=100, total_cents=10000,
                                          advance_percent=50, status="approved")

    @staticmethod
    def text_of(data):
        import re
        import zlib

        stream = re.search(rb"stream\n(.*?)\nendstream", data, re.S).group(1)
        return zlib.decompress(stream).decode("latin-1")

    def test_invoice_then_receipt(self):
        from .models import Payment

        self.client.force_login(self.client_user)
        mail.outbox.clear()
        self.client.post(reverse("portal:quote_approve", args=[self.quote.pk]))  # already approved: refused, nothing sent
        self.quote.status = "sent"
        self.quote.save()
        self.client.post(reverse("portal:quote_approve", args=[self.quote.pk]))
        pay = Payment.objects.get()
        # The payment request email carries the invoice.
        request_mail = [m for m in mail.outbox if m.subject.startswith("Payment request")][0]
        name, content, kind = request_mail.attachments[0]
        self.assertEqual((name, kind), (f"Zen-Edits-invoice-{pay.number}.pdf", "application/pdf"))
        self.assertTrue(content.startswith(b"%PDF-1.4"))

        url = reverse("portal:payment_pdf", args=[pay.pk])
        res = self.client.get(url)
        self.assertEqual(res["Content-Type"], "application/pdf")
        self.assertIn("inline", res["Content-Disposition"])
        text = self.text_of(res.content)
        for expected in ["INVOICE", "AMOUNT DUE", "$50.00", "Edumi", "https://pay.example.com/kroma", "SWIFT: TESTBDDH", pay.number]:
            self.assertIn(expected, text)
        self.assertIn("Zo\xeb M\xfcller", text)  # accents print with the built-in fonts
        self.assertIn(b"/URI (https://pay.example.com/kroma)", res.content)  # the link is clickable
        self.assertContains(self.client.get(self.project.get_absolute_url()), f"Invoice {pay.number} (PDF)")
        # Nobody else gets it.
        self.client.force_login(make_client("eve@example.com"))
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)

        # Once the money is confirmed it's a receipt, and the email to the client carries it.
        self.client.force_login(self.staff)
        mail.outbox.clear()
        self.client.post(reverse("portal:payment_confirm", args=[pay.pk]))
        receipt_mail = mail.outbox[-1]
        self.assertEqual(receipt_mail.to, [self.client_user.email])
        self.assertEqual(receipt_mail.attachments[0][0], f"Zen-Edits-receipt-{pay.number}.pdf")
        self.client.force_login(self.client_user)
        text = self.text_of(self.client.get(url).content)
        self.assertIn("RECEIPT", text)
        self.assertIn("PAID", text)
        self.assertIn("Payment received", text)
        self.assertNotIn("How to pay", text)

    def test_cancelled_requests_are_staff_only(self):
        from .models import Payment

        pay = Payment.objects.create(project=self.project, kind="balance", amount_cents=5000, status="cancelled")
        url = reverse("portal:payment_pdf", args=[pay.pk])
        self.client.force_login(self.client_user)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.staff)
        self.assertIn("CANCELLED", self.text_of(self.client.get(url).content))

    def test_resend_sends_attachments(self):
        import base64

        from django.core.mail import EmailMessage

        from studio.email import resend_payload

        msg = EmailMessage("Hi", "Body", "a@example.com", ["b@example.com"])
        msg.attach("invoice.pdf", b"%PDF-1.4 test", "application/pdf")
        payload = resend_payload(msg)
        self.assertEqual(payload["attachments"][0]["filename"], "invoice.pdf")
        self.assertEqual(base64.b64decode(payload["attachments"][0]["content"]), b"%PDF-1.4 test")


class PrefetchTests(TestCase):
    """Chrome loads app pages while the pointer rests on a link (speculation rules in app_base.html)."""

    def setUp(self):
        self.client_user = make_client()
        self.project = Project.objects.create(client=self.client_user, title="Spring catalog")
        self.client.force_login(self.client_user)
        self.url = reverse("portal:project", args=[self.project.pk])

    def test_page_fetched_ahead_is_marked_read_only_once_it_is_shown(self):
        res = self.client.get(self.url, headers={"Sec-Purpose": "prefetch"})
        self.assertContains(res, 'data-read-on-open="1"')
        self.assertContains(res, 'type="speculationrules"')
        self.project.refresh_from_db()
        self.assertIsNone(self.project.client_read_at)
        self.client.get(reverse("portal:thread", args=[self.project.pk]) + "?after=0&read=1")
        self.project.refresh_from_db()
        self.assertIsNotNone(self.project.client_read_at)

    def test_opening_a_page_normally_marks_it_read_at_once(self):
        res = self.client.get(self.url)
        self.assertNotContains(res, "data-read-on-open")
        self.project.refresh_from_db()
        self.assertIsNotNone(self.project.client_read_at)


@override_settings(MEDIA_ROOT=MEDIA, R2_ACCESS_KEY_ID="", R2_SECRET_ACCESS_KEY="")
class ChatToolsTests(TestCase):
    """Replies, change requests on delivered photos, edits and deletes, and before/after."""

    def setUp(self):
        from .models import Message
        from .views import record_message

        self.client_user = make_client()
        self.staff = User.objects.create_user("boss", "boss@example.com", "x", is_staff=True, first_name="Munna")
        self.project = Project.objects.create(client=self.client_user, title="Spring catalog")
        self.url = reverse("portal:thread", args=[self.project.pk])
        original = Attachment.objects.create(project=self.project, uploaded_by=self.client_user, name="Shoe_01.jpg", key="t/a.jpg",
                                             size=10, content_type="image/jpeg", is_uploaded=True, thumb_key="t/a-thumb.webp")
        self.client_msg = Message.objects.create(project=self.project, sender=self.client_user, body="Here are the shoes")
        original.message = self.client_msg
        original.save()
        self.delivery = Message.objects.create(project=self.project, sender=self.staff, from_staff=True, body="Done")
        self.edited = Attachment.objects.create(project=self.project, uploaded_by=self.staff, from_staff=True, name="shoe_01-edited.png",
                                                key="t/b.png", size=10, content_type="image/png", is_uploaded=True,
                                                thumb_key="t/b-thumb.webp", message=self.delivery)
        record_message(self.project, self.delivery)

    def test_before_after_reply_and_change_request(self):
        from .models import Message

        self.client.force_login(self.client_user)
        page = self.client.get(self.project.get_absolute_url())
        # The retouched photo is matched to the client's original by file name.
        self.assertContains(page, 'data-original-name="Shoe_01.jpg"')
        self.assertContains(page, "Ask for a change")

        first = self.client.get(self.url, {"after": 0}).json()
        r = self.client.post(self.url, {"body": "Thanks!", "reply_to": self.delivery.pk, "after": first["last_id"]})
        self.assertIn("chat-quote", r.json()["html"])
        self.assertEqual(Message.objects.get(body="Thanks!").reply_to, self.delivery)

        r = self.client.post(self.url, {"body": "", "about_file": self.edited.pk, "change": "1"})
        self.assertEqual(r.status_code, 400)
        self.client.post(self.url, {"body": "A bit more shadow please", "about_file": self.edited.pk, "change": "1"})
        change = Message.objects.get(kind=Message.Kind.CHANGE)
        self.assertEqual(change.about_file, self.edited)
        self.assertIn("Change requested on shoe_01-edited.png", mail.outbox[-1].subject)
        side = self.client.get(self.project.get_absolute_url())
        self.assertContains(side, "1 open")

        # HQ marks it done; the client's open chat picks that up on its next check.
        stamp_before = self.client.get(self.url, {"after": 0}).json()
        self.client.force_login(self.staff)
        r = self.client.post(reverse("portal:message_resolve", args=[change.pk]))
        self.assertEqual(r.status_code, 200)
        change.refresh_from_db()
        self.assertIsNotNone(change.resolved_at)
        self.client.force_login(self.client_user)
        later = self.client.get(self.url, {"after": stamp_before["last_id"], "stamp": stamp_before["stamp"]}).json()
        self.assertIn(str(change.pk), later["updates"])
        self.assertIn("Done", later["updates"][str(change.pk)])
        # Only HQ can mark a change as done.
        self.assertEqual(self.client.post(reverse("portal:message_resolve", args=[change.pk])).status_code, 404)

    def test_edit_and_delete_own_messages_for_a_while(self):
        from datetime import timedelta

        from django.utils import timezone as tz

        from .models import Message

        self.client.force_login(self.client_user)
        mine = Message.objects.create(project=self.project, sender=self.client_user, body="Helo")
        r = self.client.post(reverse("portal:message_edit", args=[mine.pk]), {"body": "Hello"})
        self.assertEqual(r.status_code, 200)
        mine.refresh_from_db()
        self.assertEqual((mine.body, bool(mine.edited_at)), ("Hello", True))
        # Someone else's message, or one with files, can't be changed or deleted.
        self.assertEqual(self.client.post(reverse("portal:message_edit", args=[self.delivery.pk]), {"body": "x"}).status_code, 400)
        self.assertEqual(self.client.post(reverse("portal:message_delete", args=[self.client_msg.pk])).status_code, 400)
        self.client.post(reverse("portal:message_delete", args=[mine.pk]))
        mine.refresh_from_db()
        self.assertEqual(mine.body, "")
        self.assertIsNotNone(mine.deleted_at)
        self.assertContains(self.client.get(self.project.get_absolute_url()), "This message was deleted.")
        old = Message.objects.create(project=self.project, sender=self.client_user, body="Old")
        Message.objects.filter(pk=old.pk).update(created=tz.now() - timedelta(minutes=Message.EDIT_MINUTES + 1))
        self.assertEqual(self.client.post(reverse("portal:message_edit", args=[old.pk]), {"body": "New"}).status_code, 400)

    def test_background_tab_does_not_mark_read(self):
        from .models import Message
        from .views import record_message

        self.client.force_login(self.client_user)
        first = self.client.get(self.url, {"after": 0}).json()
        Project.objects.filter(pk=self.project.pk).update(client_read_at=None)
        msg = Message.objects.create(project=self.project, sender=self.staff, from_staff=True, body="Ping")
        record_message(self.project, msg)
        self.client.get(self.url, {"after": first["last_id"], "stamp": first["stamp"], "hidden": "1"})
        self.assertIsNone(Project.objects.get(pk=self.project.pk).client_read_at)

    def test_stems(self):
        from .views import photo_stem

        self.assertEqual(photo_stem("Shoe_01-Edited.PNG"), "shoe_01")
        self.assertEqual(photo_stem("IMG 2041 final v2.tif"), "img 2041")
        self.assertEqual(photo_stem("ring.jpg"), "ring")


class D1LimitTests(TestCase):
    def test_chat_queries_stay_under_d1_column_limit(self):
        """D1 refuses a result with more than 100 columns: every query the chat runs must stay below it."""
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        from .models import Message
        from .views import MESSAGE_QUERY_COLUMNS_MAX, load_messages

        user = make_client()
        project = Project.objects.create(client=user, title="T")
        first = Message.objects.create(project=project, sender=user, body="a")
        Message.objects.create(project=project, sender=user, body="b", reply_to=first)
        with CaptureQueriesContext(connection) as ctx:
            load_messages(project)
        for q in ctx.captured_queries:
            select = q["sql"].split(" FROM ")[0]
            self.assertLess(select.count(",") + 1, MESSAGE_QUERY_COLUMNS_MAX, select[:200])


@override_settings(MEDIA_ROOT=MEDIA, R2_ACCESS_KEY_ID="", R2_SECRET_ACCESS_KEY="", STUDIO={
    "name": "Zen Edits", "email": "studio@example.com", "whatsapp": "", "location": "Savar", "legal_entity": "Edumi", "site_url": "",
})
class AuditTests(TestCase):
    def setUp(self):
        self.client_user = make_client()
        self.staff = User.objects.create_user("boss", "boss@example.com", "Very-long-pass-123", is_staff=True)
        self.project = Project.objects.create(client=self.client_user, title="Spring catalog")

    def test_wrong_passwords_lock_the_login_for_a_while(self):
        from studio import limits

        for _ in range(limits.LIMITS["login-name"][0]):
            self.client.post(reverse("portal:login"), {"username": "anna@studio.com", "password": "nope-nope-nope"})
        res = self.client.post(reverse("portal:login"), {"username": "anna@studio.com", "password": "Very-long-pass-123"})
        self.assertContains(res, "Too many tries")
        self.assertNotIn("_auth_user_id", self.client.session)
        # The admin log-in counts too.
        for _ in range(limits.LIMITS["login-name"][0]):
            self.client.post("/admin/login/", {"username": "boss", "password": "nope-nope-nope"})
        self.client.post("/admin/login/", {"username": "boss", "password": "Very-long-pass-123"})
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_reset_emails_are_limited(self):
        for _ in range(5):
            self.client.post(reverse("portal:password_reset"), {"email": "anna@studio.com"})
        self.assertEqual(len(mail.outbox), 3)

    def test_approving_twice_asks_for_the_advance_once(self):
        from .models import Payment, Quote

        self.client.force_login(self.staff)
        self.client.post(reverse("portal:quote_create", args=[self.project.pk]), {"photos": 10, "price": "1.00", "advance": "50"})
        quote = Quote.objects.get()
        self.client.force_login(self.client_user)
        self.client.post(reverse("portal:quote_approve", args=[quote.pk]))
        second = self.client.post(reverse("portal:quote_approve", args=[quote.pk]))
        self.assertEqual(second.status_code, 400)
        self.assertEqual(Payment.objects.count(), 1)

    @override_settings(PORTAL_DIRECT_MAX_MB=1)
    def test_an_upload_bigger_than_announced_is_refused(self):
        import json

        from django.core.files.base import ContentFile
        from django.core.files.storage import default_storage

        from .models import Attachment

        self.client.force_login(self.client_user)
        start = self.client.post(reverse("portal:file_start", args=[self.project.pk]), json.dumps({"name": "big.tif", "size": 10}),
                                 content_type="application/json").json()
        att = Attachment.objects.get(pk=start["id"])
        default_storage.save(att.key, ContentFile(b"0" * (1024 * 1024 + 1)))  # more than it said
        res = self.client.post(start["done_url"])
        self.assertEqual(res.status_code, 400)
        self.assertFalse(Attachment.objects.filter(pk=att.pk).exists())

    def test_client_messages_alert_the_teams_own_inboxes(self):
        from hq.models import MailSettings

        settings_row = MailSettings.load()
        settings_row.forward_to = "one@team.test\ntwo@team.test"
        settings_row.save()
        self.client.force_login(self.client_user)
        self.client.post(reverse("portal:thread", args=[self.project.pk]), {"body": "Here are the photos"})
        self.assertEqual(mail.outbox[-1].to, ["one@team.test", "two@team.test"])
        self.assertIn("Here are the photos", mail.outbox[-1].body)


@override_settings(STUDIO={
    "name": "Zen Edits", "email": "studio@example.com", "whatsapp": "", "location": "Savar", "legal_entity": "Edumi", "site_url": "",
})
class ReviewTests(TestCase):
    """Clients write reviews in the portal; nothing reaches the site until the team publishes it."""

    def setUp(self):
        from studio.models import Testimonial

        self.Testimonial = Testimonial
        self.anna = make_client()
        self.anna.last_name = "Miller"
        self.anna.save()
        self.project = Project.objects.create(client=self.anna, title="Spring catalog")
        self.client.force_login(self.anna)
        self.data = {"quote": "Clean clipping paths on 300 shoes, back the next morning.", "name": "Anna M.",
                     "role": "Owner, Miller Goods", "country": "United States", "permission": "on"}

    def test_only_after_a_delivery(self):
        page = self.client.get(reverse("portal:home"))
        self.assertNotContains(page, reverse("portal:review"))
        self.client.post(reverse("portal:review"), self.data)
        self.assertFalse(self.Testimonial.objects.exists())
        self.assertContains(self.client.get(reverse("portal:review")), "Nothing to review yet")

    def test_review_is_saved_hidden_and_the_team_is_told(self):
        self.project.status = Project.Status.DELIVERED
        self.project.save()
        page = self.client.get(reverse("portal:home"))
        self.assertContains(page, reverse("portal:review"))
        self.assertContains(self.client.get(reverse("portal:review")), 'value="Anna M."')
        response = self.client.post(reverse("portal:review"), self.data)
        self.assertRedirects(response, reverse("portal:home"))
        item = self.Testimonial.objects.get()
        self.assertEqual((item.client, item.permission, item.is_published), (self.anna, True, False))
        self.assertFalse(self.Testimonial.for_site().exists())
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Permission to publish: Yes", mail.outbox[0].body)
        self.assertEqual(mail.outbox[0].to, ["studio@example.com"])
        # Asked once: the prompt goes away after a review.
        self.assertNotContains(self.client.get(reverse("portal:home")), reverse("portal:review"))

    def test_without_permission_it_stays_private(self):
        self.project.status = Project.Status.CLOSED
        self.project.save()
        data = dict(self.data)
        del data["permission"]
        self.client.post(reverse("portal:review"), data)
        item = self.Testimonial.objects.get()
        self.assertFalse(item.permission)
        self.assertIn("Keep it private", mail.outbox[0].body)
        item.is_published = True
        from django.core.exceptions import ValidationError

        with self.assertRaises(ValidationError):
            item.full_clean()

    def test_short_reviews_and_floods_are_refused(self):
        self.project.status = Project.Status.DELIVERED
        self.project.save()
        short = self.client.post(reverse("portal:review"), dict(self.data, quote="Great"))
        self.assertContains(short, "at least a sentence")
        for _ in range(4):
            self.client.post(reverse("portal:review"), self.data)
        self.assertEqual(self.Testimonial.objects.count(), 3)

    def test_other_clients_and_staff(self):
        User.objects.create_user("boss", "boss@example.com", "x", is_staff=True)
        self.client.force_login(User.objects.get(username="boss"))
        self.assertEqual(self.client.get(reverse("portal:review")).status_code, 302)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("portal:review")).status_code, 302)
