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
        self.client.post(reverse("studio:contact"), {"name": "A", "email": "a@example.com", "message": "Hi"})
        self.client.post(reverse("studio:contact"), {"name": "B", "email": "b@example.com", "message": "Hi", "news": "on"})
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
            "notes": "Photos at https://drive.google.com/x",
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
