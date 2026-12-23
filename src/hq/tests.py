from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from studio.limits import human_stamp
from .models import Campaign, Contact

User = get_user_model()


@override_settings(RESEND_API_KEY="")
class HqTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user("boss", "boss@example.com", "x", is_staff=True)

    def test_hq_is_staff_only(self):
        self.assertEqual(self.client.get(reverse("hq:home")).status_code, 302)
        client = User.objects.create_user("c@example.com", "c@example.com", "x")
        self.client.force_login(client)
        self.assertEqual(self.client.get(reverse("hq:home")).status_code, 302)
        self.client.force_login(self.staff)
        for name in ["home", "inbox", "clients", "tests", "inquiries", "contacts", "campaigns", "campaign_new", "contacts_import"]:
            self.assertEqual(self.client.get(reverse(f"hq:{name}")).status_code, 200, name)

    def test_import_keeps_unsubscribes(self):
        gone = Contact.objects.create(email="gone@example.com", subscribed=False)
        self.client.force_login(self.staff)
        self.client.post(reverse("hq:contacts_import"), {
            "data": "new@example.com, New Person, Shop\ngone@example.com\nnot-an-email", "agreed": "on",
        })
        self.assertTrue(Contact.objects.get(email="new@example.com").subscribed)
        gone.refresh_from_db()
        self.assertFalse(gone.subscribed)

    def test_campaign_sends_in_batches_with_unsubscribe(self):
        for i in range(3):
            Contact.objects.create(email=f"p{i}@example.com", name=f"Person {i}", subscribed=True)
        Contact.objects.create(email="no@example.com", subscribed=False)
        c = Campaign.objects.create(subject="Hello {name}", body="Hi {name},\n\nNew prices: https://zenedits.com")
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse("hq:campaign", args=[c.pk])).status_code, 200)
        self.client.post(reverse("hq:campaign_start", args=[c.pk]))
        data = self.client.post(reverse("hq:campaign_send_batch", args=[c.pk])).json()
        self.assertTrue(data["done"])
        self.assertEqual(data["sent"], 3)
        self.assertEqual(len(mail.outbox), 3)
        first = mail.outbox[0]
        self.assertEqual(first.subject, "Hello Person")
        self.assertIn("List-Unsubscribe", first.extra_headers)
        self.assertNotIn("no@example.com", [m.to[0] for m in mail.outbox])
        c.refresh_from_db()
        self.assertEqual(c.status, Campaign.Status.SENT)

    def test_unsubscribe_link_and_one_click(self):
        a = Contact.objects.create(email="a@example.com", subscribed=True)
        b = Contact.objects.create(email="b@example.com", subscribed=True)
        url = reverse("unsubscribe", args=[a.token])
        self.assertContains(self.client.get(url), "Unsubscribe?")
        self.client.post(url)
        a.refresh_from_db()
        self.assertFalse(a.subscribed)
        r = self.client.post(reverse("unsubscribe", args=[b.token]), {"List-Unsubscribe": "One-Click"})
        self.assertEqual(r.status_code, 200)
        b.refresh_from_db()
        self.assertFalse(b.subscribed)

    def test_public_forms_only_subscribe_with_consent(self):
        self.client.post(reverse("studio:contact"), {"name": "A", "email": "a@example.com", "message": "Hi", **human_stamp()})
        self.client.post(reverse("studio:contact"), {"name": "B", "email": "b@example.com", "message": "Hi", "news": "on", **human_stamp()})
        self.assertFalse(Contact.objects.get(email="a@example.com").subscribed)
        self.assertTrue(Contact.objects.get(email="b@example.com").subscribed)


class DeliveryTests(TestCase):
    def setUp(self):
        from portal.models import Project

        self.staff = User.objects.create_user("boss", "boss@example.com", "x", is_staff=True)
        self.anna = User.objects.create_user("anna@example.com", "anna@example.com", "x", first_name="Anna")
        self.Project = Project

    def make(self, title, hours=None, **kw):
        from datetime import timedelta

        from django.utils import timezone

        deadline = timezone.now() + timedelta(hours=hours) if hours is not None else None
        return self.Project.objects.create(client=self.anna, title=title, deadline=deadline, **kw)

    def test_approving_a_quote_sets_the_deadline(self):
        from datetime import date

        from django.utils import timezone

        from portal.models import Quote

        p = self.make("Catalog")
        q = Quote.objects.create(project=p, created_by=self.staff, photos=10, price_cents=100, total_cents=1000,
                                 delivery_date=date(2026, 12, 24))
        self.client.force_login(self.anna)
        self.client.post(reverse("portal:quote_approve", args=[q.pk]))
        p.refresh_from_db()
        when = timezone.localtime(p.deadline)
        self.assertEqual((when.year, when.month, when.day, when.hour, when.minute), (2026, 12, 24, 23, 59))
        self.assertEqual(str(when.tzinfo), "Asia/Dhaka")

    def test_free_tests_are_due_in_24_hours(self):
        from datetime import timedelta

        from django.utils import timezone

        self.client.post(reverse("studio:free_test"), {
            "name": "Ana Silva", "email": "ana@example.com", "password": "Very-long-pass-123", "volume": "once",
            "notes": "Photos at https://drive.google.com/x", **human_stamp(),
        })
        p = self.Project.objects.get(is_free_test=True)
        self.assertAlmostEqual((p.deadline - timezone.now()).total_seconds(), timedelta(hours=24).total_seconds(), delta=60)

    def test_deliveries_list(self):
        from portal.models import Attachment

        late = self.make("Late catalog", hours=-3)
        soon = self.make("Soon lookbook", hours=5)
        later = self.make("Later shoot", hours=50)
        self.make("No date yet")
        self.make("Already sent", hours=2, status="delivered")
        sample_back = self.make("Free test, sample back", hours=1, is_free_test=True)
        Attachment.objects.create(project=sample_back, uploaded_by=self.staff, from_staff=True, name="s.jpg", key="k", size=1, is_uploaded=True)
        self.client.force_login(self.anna)
        self.assertEqual(self.client.get(reverse("hq:deliveries")).status_code, 302)
        self.client.force_login(self.staff)
        res = self.client.get(reverse("hq:deliveries"))
        titles = [p.title for p in res.context["items"]]
        self.assertEqual(titles, ["Late catalog", "Soon lookbook", "Later shoot"])  # soonest first, done work left out
        self.assertEqual(res.context["counts"], {"overdue": 1, "today": 1, "none": 1, "due": 3})
        self.assertContains(res, "Overdue 3 h 0 m")
        self.assertContains(res, "4 h 59 m left")
        self.assertContains(res, "2 d 1 h left")
        self.assertEqual([p.title for p in self.client.get(reverse("hq:deliveries"), {"show": "none"}).context["items"]], ["No date yet"])
        # The sidebar counts what's overdue or due within a day.
        self.assertContains(self.client.get(reverse("hq:home")), 'title="Due within 24 hours or overdue">2<')

        # Staff move a deadline, in Dhaka time.
        from django.utils import timezone

        res = self.client.post(reverse("hq:set_deadline", args=[later.pk]),
                               {"deadline": "2026-12-31T18:30", "next": "/hq/deliveries/?show=due"})
        self.assertRedirects(res, "/hq/deliveries/?show=due", fetch_redirect_response=False)
        later.refresh_from_db()
        when = timezone.localtime(later.deadline)
        self.assertEqual((when.day, when.hour, when.minute), (31, 18, 30))
        # Clearing it is allowed; nonsense isn't.
        self.client.post(reverse("hq:set_deadline", args=[soon.pk]), {"deadline": ""})
        soon.refresh_from_db()
        self.assertIsNone(soon.deadline)
        self.client.post(reverse("hq:set_deadline", args=[late.pk]), {"deadline": "soon"})
        late.refresh_from_db()
        self.assertIsNotNone(late.deadline)
        # The project page shows it too.
        self.assertContains(self.client.get(reverse("hq:project", args=[late.pk])), "Delivery deadline")


class MailTests(TestCase):
    """hello@ in HQ: incoming mail as conversations, replies and new mail sent from HQ."""

    def setUp(self):
        from django.core.files.storage import default_storage  # noqa: F401

        self.staff = User.objects.create_user("boss", "boss@example.com", "x", is_staff=True, first_name="Munna")
        self.client.force_login(self.staff)

    def raw(self, subject="Quote for 300 shoes", body="Hi, can you do 300 shoes?", msg_id="<a1@shop.example>", reply_to=None, attach=True):
        from email.message import EmailMessage as Msg

        m = Msg()
        m["From"] = "Sarah Miller <sarah@shop.example>"
        m["To"] = "hello@zenedits.com"
        m["Subject"] = subject
        m["Message-ID"] = msg_id
        if reply_to:
            m["In-Reply-To"] = reply_to
        m.set_content(body)
        m.add_alternative(f"<p>{body}</p>", subtype="html")
        if attach:
            m.add_attachment(b"\xff\xd8\xff fake jpeg", maintype="image", subtype="jpeg", filename="sample shoe.jpg")
        return m.as_bytes()

    def test_send_from_addresses_and_who_may_use_them(self):
        from django.core import mail as outbox

        from hq import mail
        from hq.models import MailSender

        thread = mail.receive(self.raw(attach=False)).thread
        abdullah = User.objects.create_user("abdullah", "a@example.com", "x", is_staff=True, first_name="Abdullah")
        matilda = MailSender.objects.create(email="matilda@zenedits.com", name="Matilda")
        own = MailSender.objects.create(email="abdullah@zenedits.com")
        own.users.add(abdullah)
        # A team member gets the team address and their own; the master admin gets every address.
        self.assertEqual({s.email for s in mail.senders_for(abdullah)}, {"hello@zenedits.com", "abdullah@zenedits.com"})
        boss = User.objects.create_superuser("master", "m@example.com", "x")
        self.assertIn(matilda, mail.senders_for(boss))
        # Abdullah can't borrow Matilda's address: the form falls back to an address he may use.
        self.client.force_login(abdullah)
        self.client.post(reverse("hq:mail_thread", args=[thread.pk]), {"body": "Hello", "sender": matilda.pk, "seen": thread.messages.last().pk})
        self.assertEqual(outbox.outbox[-1].from_email, "Zen Edits <hello@zenedits.com>")
        # The master admin sends as Matilda: her name shows and signs the mail.
        self.client.force_login(boss)
        last = thread.messages.last().pk
        self.client.post(reverse("hq:mail_thread", args=[thread.pk]), {"body": "Sure, here's the price.", "sender": matilda.pk, "seen": last})
        sent = outbox.outbox[-1]
        self.assertEqual(sent.from_email, "Matilda from Zen Edits <matilda@zenedits.com>")
        self.assertIn("\nMatilda\nZen Edits", sent.body)
        self.assertEqual(thread.messages.last().from_email, "matilda@zenedits.com")
        # The next reply starts from the address the conversation last went out from.
        self.assertEqual(mail.default_sender(thread, boss), matilda)
        page = self.client.get(reverse("hq:mail_thread", args=[thread.pk]))
        self.assertContains(page, f'value="{matilda.pk}" data-signer="Matilda" selected')
        # The first person to answer looks after the conversation.
        thread.refresh_from_db()
        self.assertEqual(thread.assigned_to, abdullah)

    def test_no_reply_on_top_of_a_colleagues(self):
        from django.core import mail as outbox

        from hq import mail

        thread = mail.receive(self.raw(attach=False)).thread
        seen = thread.messages.last().pk
        colleague = User.objects.create_user("abdullah", "a@example.com", "x", is_staff=True, first_name="Abdullah")
        # Abdullah starts writing: Munna sees it.
        self.client.force_login(colleague)
        self.client.post(reverse("hq:mail_live", args=[thread.pk]))
        self.client.force_login(self.staff)
        live = self.client.get(reverse("hq:mail_live", args=[thread.pk]), {"seen": seen}).json()
        self.assertEqual((live["writing"], live["new"]), ("Abdullah", False))
        # Abdullah sends first.
        self.client.force_login(colleague)
        self.client.post(reverse("hq:mail_thread", args=[thread.pk]), {"body": "Yes we can.", "seen": seen})
        self.assertEqual(len(outbox.outbox), 1)
        # Munna's page still thinks the client's mail is the newest: his reply is held, and kept.
        self.client.force_login(self.staff)
        live = self.client.get(reverse("hq:mail_live", args=[thread.pk]), {"seen": seen}).json()
        self.assertEqual((live["writing"], live["new"], live["new_who"]), ("", True, "Abdullah"))
        r = self.client.post(reverse("hq:mail_thread", args=[thread.pk]), {"body": "Yes, we can do it.", "seen": seen}, follow=True)
        self.assertEqual(len(outbox.outbox), 1)
        self.assertContains(r, "Abdullah replied at")
        self.assertContains(r, "Yes, we can do it.</textarea>")
        # Having read it, he can still send.
        newest = thread.messages.last().pk
        self.client.post(reverse("hq:mail_thread", args=[thread.pk]), {"body": "Yes, we can do it.", "seen": newest})
        self.assertEqual(len(outbox.outbox), 2)

    def test_master_admin_manages_send_from_addresses(self):
        from hq.models import MailSender

        r = self.client.post(reverse("hq:mail_settings"), {"action": "sender_add", "email": "amelia", "name": "Amelia"}, follow=True)
        self.assertContains(r, "Only the master admin")
        self.assertFalse(MailSender.objects.filter(email="amelia@zenedits.com").exists())
        boss = User.objects.create_superuser("master", "m@example.com", "x")
        self.client.force_login(boss)
        self.client.post(reverse("hq:mail_settings"), {"action": "sender_add", "email": "amelia", "name": "Amelia"})
        amelia = MailSender.objects.get(email="amelia@zenedits.com")
        self.assertEqual(amelia.name, "Amelia")
        r = self.client.post(reverse("hq:mail_settings"), {"action": "sender_add", "email": "amelia@gmail.com"}, follow=True)
        self.assertContains(r, "have to end in @zenedits.com")
        self.client.post(reverse("hq:mail_settings"), {"action": "sender_save", "id": amelia.pk, "name": "Amelia", "users": [self.staff.pk]})
        self.assertEqual(list(amelia.users.all()), [self.staff])
        page = self.client.get(reverse("hq:mail_settings"))
        self.assertContains(page, "amelia@zenedits.com")
        self.assertContains(page, "hello@zenedits.com")
        hello = MailSender.objects.get(email="hello@zenedits.com")
        self.client.post(reverse("hq:mail_settings"), {"action": "sender_delete", "id": hello.pk})
        self.assertTrue(MailSender.objects.filter(pk=hello.pk).exists())

    def test_parse(self):
        from hq import mail

        data = mail.parse(self.raw())
        self.assertEqual((data["from_email"], data["from_name"]), ("sarah@shop.example", "Sarah Miller"))
        self.assertEqual(data["body"], "Hi, can you do 300 shoes?")
        self.assertEqual(data["attachments"][0][:2], ("sample shoe.jpg", "image/jpeg"))
        self.assertEqual(mail.parse(self.raw(subject="Fwd: Re: Hello"))["subject"], "Fwd: Re: Hello")
        self.assertEqual(mail.subject_key("RE: Fwd: Hello"), "hello")

    def test_receive_reply_and_threading(self):
        from django.core import mail as outbox

        from hq import mail
        from hq.models import MailMessage, MailThread

        first = mail.receive(self.raw())
        thread = first.thread
        self.assertTrue(thread.unread)
        self.assertEqual(first.attachments.get().name, "sample shoe.jpg")
        mail.receive(self.raw())  # the same mail delivered twice
        self.assertEqual(MailMessage.objects.count(), 1)

        # The list shows it, unread; opening it marks it read.
        r = self.client.get(reverse("hq:mail"))
        self.assertContains(r, "Sarah Miller")
        self.assertContains(r, "Quote for 300 shoes")
        r = self.client.get(reverse("hq:mail_thread", args=[thread.pk]))
        self.assertContains(r, "can you do 300 shoes")
        self.assertContains(r, reverse("hq:mail_file", args=[first.attachments.get().pk]))
        thread.refresh_from_db()
        self.assertFalse(thread.unread)

        # Reply from HQ: sent from the studio address, threaded for the client's mail app.
        r = self.client.post(reverse("hq:mail_thread", args=[thread.pk]), {"body": "Yes, from $0.80 a photo."})
        sent = outbox.outbox[-1]
        self.assertEqual(sent.to, ["sarah@shop.example"])
        self.assertEqual(sent.subject, "Re: Quote for 300 shoes")
        self.assertEqual(sent.extra_headers["In-Reply-To"], "<a1@shop.example>")
        out = MailMessage.objects.get(direction="out")
        self.assertEqual((out.thread, out.sent_by), (thread, self.staff))

        # Her answer to our reply joins the same conversation and marks it unread.
        mail.receive(self.raw(subject="Re: Quote for 300 shoes", body="Great, sending now", msg_id="<a2@shop.example>", reply_to=out.message_id, attach=False))
        self.assertEqual(MailThread.objects.count(), 1)
        thread.refresh_from_db()
        self.assertTrue(thread.unread)
        self.assertEqual(thread.messages.count(), 3)

        # Files are downloadable by staff only.
        att = first.attachments.get()
        self.assertEqual(b"".join(self.client.get(reverse("hq:mail_file", args=[att.pk])).streaming_content), b"\xff\xd8\xff fake jpeg")
        self.client.logout()
        self.assertEqual(self.client.get(reverse("hq:mail_file", args=[att.pk])).status_code, 302)

    def test_new_email_and_forward_settings(self):
        from django.core import mail as outbox

        from hq.models import MailSettings, MailThread

        r = self.client.post(reverse("hq:mail_new"), {"to": "lead@agency.example", "subject": "Photo editing for your clients", "body": "Hi Tom"})
        thread = MailThread.objects.get()
        self.assertRedirects(r, reverse("hq:mail_thread", args=[thread.pk]))
        self.assertEqual(outbox.outbox[-1].subject, "Photo editing for your clients")
        # A first mail to someone who hasn't written to us says how to stop hearing from us, and where we are.
        first = outbox.outbox[-1]
        self.assertIn("won't email you again", first.alternatives[0][0])
        self.assertIn("won't email you again", first.body)
        self.assertIn("is run by", first.body)
        self.assertEqual(self.client.post(reverse("hq:mail_new"), {"to": "not-an-email", "subject": "x", "body": "y"}).status_code, 200)

        self.client.post(reverse("hq:mail_settings"), {"forward_to": "a@gmail.com\nb@gmail.com, nonsense"})
        self.assertEqual(MailSettings.load().addresses(), ["a@gmail.com", "b@gmail.com"])
        self.assertContains(self.client.get(reverse("hq:home")), 'href="/hq/mail/"')

    def test_branded_reply_with_template_button_and_quote(self):
        from django.core import mail as outbox

        from hq import mail
        from hq.models import MailMessage, MailTemplate

        thread = mail.receive(self.raw(attach=False)).thread
        thread.contact_name = "Sarah Miller"
        thread.save()
        self.client.post(reverse("hq:mail_thread", args=[thread.pk]), {
            "body": "Hi {name},\n\nYour photos are ready.", "button_text": "Open your project", "button_url": "https://zenedits.com/portal/",
            "style": "simple",
        })
        sent = outbox.outbox[-1]
        html = sent.alternatives[0][0]
        # Simple: one email laid out like a typed mail (no logo picture, no layout tables, no social links), so Gmail
        # keeps it out of Promotions: her first name, the link, the sender's signature and her mail quoted.
        self.assertNotIn("<img", html)
        self.assertNotIn("<table", html)
        self.assertNotIn("instagram.com", html)
        self.assertIn("Hi Sarah,", html)
        self.assertIn('href="https://zenedits.com/portal/" style="color:#2F4FE8;font-weight:bold;">Open your project</a>', html)
        self.assertIn(">Munna</div>", html)
        self.assertIn("can you do 300 shoes", html)
        self.assertNotIn("won't email you again", html)  # she wrote first: no opt-out line in a reply
        self.assertIn("is run by", html)
        self.assertIn("Open your project: https://zenedits.com/portal/", sent.body)
        self.assertIn("-- \nMunna\nZen Edits", sent.body)
        self.assertIn("> Hi, can you do 300 shoes?", sent.body)
        # HQ keeps the message itself, without the signature or the quote.
        self.assertEqual(MailMessage.objects.get(direction="out").body, "Hi Sarah,\n\nYour photos are ready.\n\nOpen your project: https://zenedits.com/portal/")

        # Plain text: no HTML part, signature still there (the new choice and an old form's box).
        self.client.post(reverse("hq:mail_thread", args=[thread.pk]), {"body": "Thanks!", "plain": "1"})
        self.assertEqual(outbox.outbox[-1].alternatives, [])
        self.assertIn("Munna", outbox.outbox[-1].body)
        self.client.post(reverse("hq:mail_thread", args=[thread.pk]), {"body": "Thanks again!", "style": "plain"})
        self.assertEqual(outbox.outbox[-1].alternatives, [])

        # Designed is the default: the logo, the card and the button, as before.
        self.client.post(reverse("hq:mail_thread", args=[thread.pk]), {
            "body": "Hi {name},\n\nAll done.", "button_text": "Open your project", "button_url": "https://zenedits.com/portal/",
        })
        designed = outbox.outbox[-1].alternatives[0][0]
        self.assertIn("/static/img/email-logo.png", designed)
        self.assertIn("background:#3A5BFF", designed)
        self.assertIn("instagram.com", designed)
        self.assertIn("is run by", designed)
        self.assertNotIn("won't email you again", designed)
        page = self.client.get(reverse("hq:mail_thread", args=[thread.pk]))
        self.assertContains(page, '<option value="designed" selected>')

        # A template blank left in stops the send, and the reply is kept for the next try.
        count = len(outbox.outbox)
        r = self.client.post(reverse("hq:mail_thread", args=[thread.pk]), {"body": "The price is [price] per photo."}, follow=True)
        self.assertEqual(len(outbox.outbox), count)
        self.assertContains(r, "Fill in [price] first")
        self.assertContains(r, "The price is [price] per photo.")
        r = self.client.post(reverse("hq:mail_thread", args=[thread.pk]), {"body": "Hi", "button_text": "Go", "button_url": "zenedits"}, follow=True)
        self.assertEqual(len(outbox.outbox), count)
        self.assertContains(r, "full web address")

        # The starter templates are offered in the reply box.
        self.assertTrue(MailTemplate.objects.filter(name="Free test: ready").exists())
        self.assertContains(self.client.get(reverse("hq:mail_thread", args=[thread.pk])), "Use a template")

    def test_designed_mail_shown_as_designed_and_inbox_order(self):
        from email.message import EmailMessage as Msg

        from hq import mail
        from hq.models import MailThread

        m = Msg()
        m["From"] = "Edumi <info@edumi.bd>"
        m["To"] = "hello@zenedits.com"
        m["Subject"] = "School software"
        m["Message-ID"] = "<news1@edumi.bd>"
        m.set_content("Fees, attendance and results in one place. https://www.edumi.bd/go/email-promo/")
        m.add_alternative('<html><head><title>x</title></head><body><h1>Edumi</h1><img src="cid:logo1"><script>alert(1)</script></body></html>', subtype="html")
        m.get_payload()[1].add_related(b"\x89PNG fake", maintype="image", subtype="png", cid="<logo1>")
        first = mail.receive(m.as_bytes())
        self.assertIn("<h1>Edumi</h1>", first.html)
        pic = first.attachments.get()
        self.assertEqual(pic.content_id, "logo1")

        # The conversation shows it in a locked-down frame; the picture inside points at HQ.
        r = self.client.get(reverse("hq:mail_thread", args=[first.thread.pk]))
        self.assertContains(r, reverse("hq:mail_html", args=[first.pk]))
        self.assertContains(r, 'sandbox="allow-same-origin allow-popups allow-popups-to-escape-sandbox"')
        self.assertNotContains(r, "picture</a>")  # shown inside the email, not listed as a file
        r = self.client.get(reverse("hq:mail_html", args=[first.pk]))
        self.assertIn("script-src 'none'", r["Content-Security-Policy"])
        self.assertEqual(r["X-Frame-Options"], "SAMEORIGIN")
        self.assertContains(r, reverse("hq:mail_file", args=[pic.pk]) + "?inline=1")
        self.assertContains(r, '<base target="_blank">')
        r = self.client.get(reverse("hq:mail_file", args=[pic.pk]), {"inline": "1"})
        self.assertEqual(r["Content-Type"], "image/png")
        self.assertNotIn("attachment", r.get("Content-Disposition", ""))

        # Newest conversation first, with a clean one-line preview.
        later = mail.receive(self.raw(attach=False))
        later.thread.last_at = first.thread.last_at + timedelta(minutes=5)
        later.thread.save()
        r = self.client.get(reverse("hq:mail"))
        self.assertEqual([t.pk for t in r.context["threads"]], [later.thread.pk, first.thread.pk])
        self.assertEqual(r.context["threads"][1].preview, "Fees, attendance and results in one place.")
        # Search looks in the text too; Unread shows only unread.
        r = self.client.get(reverse("hq:mail"), {"q": "attendance"})
        self.assertEqual([t.pk for t in r.context["threads"]], [first.thread.pk])
        MailThread.objects.filter(pk=first.thread.pk).update(unread=False)
        r = self.client.get(reverse("hq:mail"), {"show": "unread"})
        self.assertEqual([t.pk for t in r.context["threads"]], [later.thread.pk])

    def test_inbox_tabs_bulk_star_assign_and_delete(self):
        from hq import mail
        from hq.models import MailMessage, MailThread

        a = mail.receive(self.raw(attach=False)).thread  # waiting for our reply
        b = MailThread.objects.create(subject="Our quote", contact_email="b@example.com", unread=False)
        MailMessage.objects.create(thread=b, direction="out", from_email="hello@zenedits.com", subject="Our quote", body="Price")
        url = reverse("hq:mail")

        r = self.client.get(url, {"show": "needs_reply"})
        self.assertEqual([t.pk for t in r.context["threads"]], [a.pk])
        self.assertContains(self.client.get(url), "Needs reply")
        self.assertNotContains(self.client.get(url), "Copies to your Gmail")  # moved to the settings page

        # Star from the list without a reload.
        r = self.client.post(reverse("hq:mail_bulk"), {"toggle_star": b.pk}, HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.json(), {"starred": True})
        self.assertEqual([t.pk for t in self.client.get(url, {"show": "starred"}).context["threads"]], [b.pk])

        # Bulk: mark read, archive.
        self.client.post(reverse("hq:mail_bulk"), {"ids": [a.pk, b.pk], "action": "read", "next": "/hq/mail/"})
        self.assertFalse(MailThread.objects.filter(unread=True).exists())
        self.client.post(reverse("hq:mail_bulk"), {"ids": [b.pk], "action": "archive"})
        self.assertEqual([t.pk for t in self.client.get(url, {"show": "archived"}).context["threads"]], [b.pk])

        # Assign to a teammate, then find it under Mine.
        self.client.post(reverse("hq:mail_thread", args=[a.pk]), {"action": "assign", "assigned_to": self.staff.pk})
        self.assertEqual([t.pk for t in self.client.get(url, {"show": "mine"}).context["threads"]], [a.pk])

        # Delete for good, files included.
        self.client.post(reverse("hq:mail_bulk"), {"ids": [b.pk], "action": "delete"})
        self.assertFalse(MailThread.objects.filter(pk=b.pk).exists())
        self.client.post(reverse("hq:mail_thread", args=[a.pk]), {"action": "delete"})
        self.assertFalse(MailThread.objects.exists())

        # The open page can ask whether anything new came in.
        r = self.client.get(reverse("hq:mail_updates"))
        self.assertEqual(r.json()["unread"], 0)

    def test_settings_page_and_bounce_reports_filed_away(self):
        from hq import mail
        from hq.models import MailSettings

        self.assertContains(self.client.get(reverse("hq:mail_settings")), "Copies to your Gmail")
        self.client.post(reverse("hq:mail_settings"), {"forward_to": "a@x.example, b@x.example"})
        self.assertEqual(MailSettings.load().addresses(), ["a@x.example", "b@x.example"])

        raw = (b"From: MAILER-DAEMON@amazonses.com\r\nTo: hello@zenedits.com\r\nSubject: Delivery Status Notification (Failure)\r\n"
               b"Message-ID: <dsn1@amazonses.com>\r\n\r\nAn error occurred while trying to deliver the mail.\r\n")
        thread = mail.receive(raw).thread
        thread.refresh_from_db()
        self.assertTrue(thread.archived)
        self.assertFalse(thread.unread)

    def test_pulse_for_badges_and_alerts(self):
        from hq import mail

        mail.receive(self.raw(attach=False))
        d = self.client.get(reverse("hq:pulse")).json()
        self.assertEqual(d["mail"], 1)
        self.assertTrue(d["mail_latest"])
        self.assertIn("Sarah", d["mail_who"])
        self.assertContains(self.client.get(reverse("hq:home")), "data-hq-pulse")

    def test_quote_split_and_preview(self):
        from hq import mail

        body = "Sounds good, go ahead.\n\nOn Sat, 19 Dec 2026 at 15:15, Zen Edits <hello@zenedits.com>\nwrote:\n> Your quote is ready."
        self.assertEqual(mail.split_quote(body), ("Sounds good, go ahead.", "On Sat, 19 Dec 2026 at 15:15, Zen Edits <hello@zenedits.com>\nwrote:\n> Your quote is ready."))
        self.assertEqual(mail.split_quote("Plain\n> quoted\n> more")[0], "Plain")
        self.assertEqual(mail.preview_text("Hi\nthere https://x.example/a\n-- \nMunna\nZen Edits"), "Hi there")

    def test_versions_in_a_set_take_turns(self):
        from django.core import mail as outbox

        from hq.models import MailTemplate

        for i in (1, 2, 3):
            MailTemplate.objects.create(name=f"Intro {i}", subject=f"Subject {i}", body=f"Hi {{name}},\n\nVersion {i}.", rotation="Intro", order=100 + i)
        sent_subjects = []
        for n in range(5):
            page = self.client.get(reverse("hq:mail_new"))
            offered = [t for t in page.context["templates"] if t.get("versions")]
            self.assertEqual(len(offered), 1)  # the set shows once
            self.assertEqual(offered[0]["name"], "Intro (3 versions)")
            tpl = offered[0]
            self.client.post(reverse("hq:mail_new"), {"to": f"lead{n}@studio.example", "subject": tpl["subject"], "body": tpl["body"], "template": tpl["id"]})
            sent_subjects.append(outbox.outbox[-1].subject)
        # Each new mail gets the version used longest ago: 1, 2, 3, then round again.
        self.assertEqual(sent_subjects, ["Subject 1", "Subject 2", "Subject 3", "Subject 1", "Subject 2"])
        self.assertEqual(MailTemplate.objects.get(name="Intro 1").sent_count, 2)
        # A mail that wasn't sent (bad address) doesn't move the set on.
        before = MailTemplate.objects.get(name="Intro 3").sent_count
        self.client.post(reverse("hq:mail_new"), {"to": "nope", "subject": "x", "body": "y", "template": MailTemplate.objects.get(name="Intro 3").pk})
        self.assertEqual(MailTemplate.objects.get(name="Intro 3").sent_count, before)
        page = self.client.get(reverse("hq:mail_templates"))
        self.assertContains(page, "Next to go")
        self.assertContains(page, "Sent 2 times")

    def test_a_form_sent_twice_sends_once(self):
        from django.core import mail as outbox

        from hq import mail
        from hq.models import MailMessage

        thread = mail.receive(self.raw(attach=False)).thread
        page = self.client.get(reverse("hq:mail_thread", args=[thread.pk]))
        key = page.context["send_key"]
        self.assertGreaterEqual(len(key), 16)
        before = len(outbox.outbox)
        for _ in range(2):  # a double click
            self.client.post(reverse("hq:mail_thread", args=[thread.pk]), {"body": "yes bro", "send_key": key})
        self.assertEqual(len(outbox.outbox), before + 1)
        self.assertEqual(MailMessage.objects.filter(thread=thread, direction="out").count(), 1)
        # The next page has a new key, so the next reply goes.
        key2 = self.client.get(reverse("hq:mail_thread", args=[thread.pk])).context["send_key"]
        self.assertNotEqual(key, key2)
        self.client.post(reverse("hq:mail_thread", args=[thread.pk]), {"body": "and another", "send_key": key2})
        self.assertEqual(len(outbox.outbox), before + 2)
        # New mail too.
        key3 = self.client.get(reverse("hq:mail_new")).context["send_key"]
        for _ in range(2):
            self.client.post(reverse("hq:mail_new"), {"to": "lead@studio.example", "subject": "Hello", "body": "Hi", "send_key": key3})
        self.assertEqual(len(outbox.outbox), before + 3)

    def test_mail_frame_can_be_sized_but_runs_no_scripts(self):
        from hq import mail
        from hq.models import MailMessage

        thread = mail.receive(self.raw(attach=False)).thread
        self.client.post(reverse("hq:mail_thread", args=[thread.pk]), {"body": "Hi"})
        out = MailMessage.objects.filter(thread=thread, direction="out").first()
        csp = self.client.get(reverse("hq:mail_html", args=[out.pk]))["Content-Security-Policy"]
        self.assertIn("sandbox allow-same-origin", csp)
        self.assertIn("script-src 'none'", csp)
        self.assertNotIn("allow-scripts", csp)

    def test_new_version_copies_into_the_set(self):
        from hq.models import MailTemplate

        tpl = MailTemplate.objects.create(name="Hello studio", subject="Hi", body="Hi {name}")
        r = self.client.post(reverse("hq:mail_templates"), {"action": "copy", "id": tpl.pk})
        copy = MailTemplate.objects.exclude(pk=tpl.pk).get(rotation="Hello studio")
        self.assertRedirects(r, f"{reverse('hq:mail_templates')}?edit={copy.pk}#tpl-form", fetch_redirect_response=False)
        tpl.refresh_from_db()
        self.assertEqual(tpl.rotation, "Hello studio")
        self.assertEqual(copy.name, "Hello studio 2")
        self.assertEqual(copy.body, "Hi {name}")

    def test_templates_page_preview_and_signature(self):
        from hq.models import MailTemplate

        r = self.client.post(reverse("hq:mail_templates"), {
            "action": "save", "name": "Welcome", "subject": "Welcome, {name}", "body": "Hi {name},\n\nGood to meet you.",
            "button_text": "See our work", "button_url": "https://zenedits.com/work/",
        })
        self.assertRedirects(r, reverse("hq:mail_templates"))
        tpl = MailTemplate.objects.get(name="Welcome")
        self.assertGreater(tpl.order, 1)
        self.assertContains(self.client.get(reverse("hq:mail_templates")), "Welcome")
        self.assertContains(self.client.get(reverse("hq:mail_new")), f'data-tpl="{tpl.pk}"')

        # Preview shows the email as it arrives, with a sample name.
        r = self.client.get(reverse("hq:mail_preview"), {"template": tpl.pk})
        self.assertContains(r, "Hi Alex,")
        self.assertContains(r, "See our work")
        r = self.client.post(reverse("hq:mail_preview"), {"to": "x@y.example", "subject": "Hello", "body": "Hi {name}", "plain": "1"})
        self.assertContains(r, "Hi there")

        # Bad link: not saved.
        self.client.post(reverse("hq:mail_templates"), {"action": "save", "id": tpl.pk, "name": "Welcome", "body": "Hi", "button_url": "nope"})
        tpl.refresh_from_db()
        self.assertEqual(tpl.button_url, "https://zenedits.com/work/")
        self.client.post(reverse("hq:mail_templates"), {"action": "delete", "id": tpl.pk})
        self.assertFalse(MailTemplate.objects.filter(pk=tpl.pk).exists())

        # The name each person signs with.
        self.client.post(reverse("hq:mail_templates"), {"action": "signature", "first_name": "Abdullah", "last_name": ""})
        self.staff.refresh_from_db()
        self.assertEqual(self.staff.first_name, "Abdullah")
        self.client.logout()
        self.assertEqual(self.client.get(reverse("hq:mail_templates")).status_code, 302)


class SesEventsTests(TestCase):
    """Bounces and spam complaints from Amazon SES (through SNS) stop campaigns to that address."""

    def setUp(self):
        import json
        from pathlib import Path

        from hq import sns

        self.data = json.loads((Path(__file__).parent / "testdata" / "sns_signed.json").read_text())
        sns._certs.clear()
        self.fetched = []

        def fake_request(method, url, *args, **kwargs):
            self.fetched.append(url)
            return (200, self.data["cert"]) if url.endswith(".pem") else (200, "<ConfirmSubscriptionResponse/>")

        from unittest import mock

        patcher = mock.patch("hq.sns.request", side_effect=fake_request)
        patcher.start()
        self.addCleanup(patcher.stop)

    def post(self, msg):
        import json

        return self.client.post(reverse("hq:ses_events"), json.dumps(msg), content_type="text/plain; charset=UTF-8")

    def test_bounce_stops_campaigns_and_notes_the_conversation(self):
        from hq.models import MailMessage, MailThread

        Contact.objects.create(email="nobody@example.com", subscribed=True)
        thread = MailThread.objects.create(subject="Hello", contact_email="nobody@example.com", unread=False)
        MailMessage.objects.create(thread=thread, direction="out", from_email="hello@zenedits.com", subject="Hello", message_id="<sent1@zenedits.com>")

        r = self.post(self.data["notification"])
        self.assertEqual(r.status_code, 200)
        c = Contact.objects.get(email="nobody@example.com")
        self.assertEqual((c.subscribed, c.mail_problem), (False, Contact.BOUNCED))
        self.assertIn("550 5.1.1", c.mail_problem_note)
        thread.refresh_from_db()
        self.assertTrue(thread.unread)
        self.assertIn("couldn't be delivered", thread.messages.last().body)
        # Signing up again doesn't put a dead address back on the list.
        Contact.remember("nobody@example.com", opted_in=True)
        self.assertFalse(Contact.objects.get(email="nobody@example.com").subscribed)

    def test_forged_or_foreign_messages_are_refused(self):
        msg = dict(self.data["notification"], Message='{"notificationType":"Complaint"}')
        self.assertEqual(self.post(msg).status_code, 403)  # signature no longer matches
        other = dict(self.data["notification"], TopicArn="arn:aws:sns:us-east-1:111111111111:zenedits-ses-events")
        self.assertEqual(self.post(other).status_code, 403)
        evil = dict(self.data["notification"], SigningCertURL="https://evil.example/sns.pem")
        self.assertEqual(self.post(evil).status_code, 403)
        self.assertFalse(Contact.objects.exists())

    def test_subscription_is_confirmed(self):
        r = self.post(self.data["subscription"])
        self.assertContains(r, "confirmed")
        self.assertTrue(self.fetched[-1].startswith("https://sns.us-east-1.amazonaws.com/?Action=ConfirmSubscription"))

    def test_complaint(self):
        from hq import bounces

        Contact.objects.create(email="angry@example.com", subscribed=True)
        bounces.record({"notificationType": "Complaint", "complaint": {"complainedRecipients": [{"emailAddress": "angry@example.com"}], "complaintFeedbackType": "abuse"}})
        c = Contact.objects.get(email="angry@example.com")
        self.assertEqual((c.subscribed, c.mail_problem), (False, Contact.COMPLAINED))
