import secrets

from django.db import models
from django.utils import timezone


def new_token():
    return secrets.token_urlsafe(18)


class Contact(models.Model):
    """Someone we can email: clients, people who asked for a free test, imported leads."""

    class Source(models.TextChoices):
        SIGNUP = "signup", "Client account"
        FREE_TEST = "free_test", "Free test"
        CONTACT_FORM = "contact_form", "Contact form"
        IMPORT = "import", "Imported"
        MANUAL = "manual", "Added by hand"

    email = models.EmailField(unique=True)
    name = models.CharField(max_length=120, blank=True)
    company = models.CharField(max_length=120, blank=True)
    source = models.CharField(max_length=20, choices=Source.choices, default=Source.MANUAL)
    subscribed = models.BooleanField("gets marketing email", default=False)
    token = models.CharField(max_length=40, unique=True, default=new_token, editable=False)
    created = models.DateTimeField(auto_now_add=True)
    unsubscribed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return self.email

    @property
    def first_name(self):
        return (self.name or "").split(" ")[0] or "there"

    def unsubscribe(self):
        self.subscribed = False
        self.unsubscribed_at = timezone.now()
        self.save(update_fields=["subscribed", "unsubscribed_at"])

    @classmethod
    def remember(cls, email, name="", company="", source=Source.MANUAL, opted_in=False):
        """Add or update a contact. Never re-subscribes someone who unsubscribed unless they opt in again."""
        email = (email or "").strip().lower()
        if not email:
            return None
        contact, created = cls.objects.get_or_create(
            email=email, defaults={"name": name[:120], "company": company[:120], "source": source, "subscribed": opted_in}
        )
        changed = []
        if not created:
            if name and not contact.name:
                contact.name = name[:120]
                changed.append("name")
            if company and not contact.company:
                contact.company = company[:120]
                changed.append("company")
            if opted_in and not contact.subscribed:
                contact.subscribed = True
                contact.unsubscribed_at = None
                changed += ["subscribed", "unsubscribed_at"]
            if changed:
                contact.save(update_fields=changed)
        return contact


class Campaign(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SENDING = "sending", "Sending"
        SENT = "sent", "Sent"

    class Audience(models.TextChoices):
        ALL = "all", "Everyone who's subscribed"
        CLIENTS = "clients", "Clients with an account"
        LEADS = "leads", "Free test and contact form"
        IMPORTED = "imported", "Imported and added by hand"

    subject = models.CharField(max_length=200)
    preview_text = models.CharField(
        max_length=200, blank=True, help_text="Shown after the subject in most inboxes."
    )
    body = models.TextField(
        help_text="Plain text. Leave a blank line between paragraphs. Links become clickable. "
        "{name} becomes the person's first name."
    )
    button_text = models.CharField(max_length=60, blank=True, help_text="Optional button, e.g. Send 3 photos free")
    button_url = models.URLField(blank=True)
    audience = models.CharField(max_length=20, choices=Audience.choices, default=Audience.ALL)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    total = models.PositiveIntegerField(default=0)
    sent_count = models.PositiveIntegerField(default=0)
    last_contact_id = models.BigIntegerField(default=0)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return self.subject

    def recipients(self):
        qs = Contact.objects.filter(subscribed=True)
        S = Contact.Source
        if self.audience == self.Audience.CLIENTS:
            qs = qs.filter(source=S.SIGNUP)
        elif self.audience == self.Audience.LEADS:
            qs = qs.filter(source__in=[S.FREE_TEST, S.CONTACT_FORM])
        elif self.audience == self.Audience.IMPORTED:
            qs = qs.filter(source__in=[S.IMPORT, S.MANUAL])
        return qs.order_by("id")
