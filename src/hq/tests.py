from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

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
        c = Campaign.objects.create(subject="Hello {name}", body="Hi {name},\n\nNew prices: https://kromapost.com")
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
        self.client.post(reverse("studio:contact"), {"name": "A", "email": "a@example.com", "message": "Hi"})
        self.client.post(reverse("studio:contact"), {"name": "B", "email": "b@example.com", "message": "Hi", "news": "on"})
        self.assertFalse(Contact.objects.get(email="a@example.com").subscribed)
        self.assertTrue(Contact.objects.get(email="b@example.com").subscribed)
