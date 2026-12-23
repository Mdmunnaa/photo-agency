import re
import secrets

from django.conf import settings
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
    # Set by Amazon SES: the address doesn't exist (bounced) or they marked our mail as spam.
    BOUNCED, COMPLAINED = "bounced", "complained"
    MAIL_PROBLEMS = [(BOUNCED, "Address bounced"), (COMPLAINED, "Marked as spam")]
    mail_problem = models.CharField(max_length=12, choices=MAIL_PROBLEMS, blank=True)
    mail_problem_at = models.DateTimeField(null=True, blank=True)
    mail_problem_note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return self.email

    @classmethod
    def stop(cls, email, problem, note=""):
        """Never send campaigns to this address again (Amazon reported a hard bounce or a spam complaint)."""
        email = (email or "").strip().lower()
        if not email:
            return None
        now = timezone.now()
        contact, _ = cls.objects.get_or_create(email=email, defaults={"source": cls.Source.MANUAL})
        if contact.subscribed:
            contact.unsubscribed_at = now
        contact.subscribed = False
        contact.mail_problem, contact.mail_problem_at, contact.mail_problem_note = problem, now, (note or "")[:255]
        contact.save(update_fields=["subscribed", "unsubscribed_at", "mail_problem", "mail_problem_at", "mail_problem_note"])
        return contact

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
            if opted_in and not contact.subscribed and not contact.mail_problem:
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
        qs = Contact.objects.filter(subscribed=True, mail_problem="")
        S = Contact.Source
        if self.audience == self.Audience.CLIENTS:
            qs = qs.filter(source=S.SIGNUP)
        elif self.audience == self.Audience.LEADS:
            qs = qs.filter(source__in=[S.FREE_TEST, S.CONTACT_FORM])
        elif self.audience == self.Audience.IMPORTED:
            qs = qs.filter(source__in=[S.IMPORT, S.MANUAL])
        return qs.order_by("id")


# ---------- Email: hello@ mail in HQ ----------

class MailSettings(models.Model):
    """One row: where copies of mail to the studio address go (addresses verified in Cloudflare Email Routing)."""

    forward_to = models.TextField(
        "Also send a copy to", blank=True,
        help_text="One address per line. Each must be a verified destination address in Cloudflare Email Routing.",
    )

    class Meta:
        verbose_name = "email settings"
        verbose_name_plural = "email settings"

    @classmethod
    def load(cls):
        return cls.objects.order_by("pk").first() or cls.objects.create()

    def addresses(self):
        return [a.strip() for a in self.forward_to.replace(",", "\n").splitlines() if "@" in a.strip()]


class MailSender(models.Model):
    """An address of ours that HQ can send from, and who in the team may use it. The master admin
    (a superuser) sets these up; superusers may send from every one of them."""

    email = models.EmailField(unique=True)
    name = models.CharField(
        max_length=80, blank=True,
        help_text="Shown as the sender and used to sign, like Matilda. Empty: signed with the name of whoever writes.",
    )
    everyone = models.BooleanField(default=False, help_text="Everyone in the team may send from it.")
    users = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="mail_senders")
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["position", "email"]

    def __str__(self):
        return self.label

    @property
    def label(self):
        return f"{self.name} <{self.email}>" if self.name else self.email


class MailThread(models.Model):
    """A conversation with one outside address, in and out."""

    subject = models.CharField(max_length=255, blank=True)
    subject_key = models.CharField(max_length=255, blank=True, db_index=True)
    contact_email = models.EmailField(db_index=True)
    contact_name = models.CharField(max_length=120, blank=True)
    unread = models.BooleanField(default=True)
    archived = models.BooleanField(default=False)
    starred = models.BooleanField(default=False)
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="mail_threads",
        help_text="Who in the team answers this conversation.",
    )
    last_at = models.DateTimeField(default=timezone.now, db_index=True)
    created = models.DateTimeField(default=timezone.now)
    # Who is writing a reply right now, so a colleague doesn't answer the same mail at the same time.
    replying_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    replying_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-last_at"]

    def delete_with_files(self):
        """Delete the conversation, its messages and the files stored for them."""
        from django.core.files.storage import default_storage

        for key in MailAttachment.objects.filter(message__thread=self).values_list("key", flat=True):
            try:
                default_storage.delete(key)
            except Exception:  # noqa: BLE001 - a missing file shouldn't stop the delete
                pass
        self.delete()

    def __str__(self):
        return f"{self.contact_email}: {self.subject}"

    @property
    def who(self):
        return self.contact_name or self.contact_email

    @property
    def initials(self):
        return initials_for(self.contact_name, self.contact_email)

    @property
    def hue(self):
        return hue_for(self.contact_email)


def initials_for(name, email):
    words = [w for w in re.split(r"[\s._-]+", (name or "").strip()) if w[:1].isalnum()]
    if len(words) >= 2:
        return (words[0][0] + words[-1][0]).upper()
    if words:
        return words[0][:2].upper()
    return (email or "?")[:2].upper()


def hue_for(text):
    """A steady color for a person's avatar, from their address."""
    return sum(ord(c) * (i + 1) for i, c in enumerate((text or "").lower())) % 360


class MailMessage(models.Model):
    IN, OUT = "in", "out"
    DIRECTIONS = [(IN, "Received"), (OUT, "Sent")]

    thread = models.ForeignKey(MailThread, null=True, blank=True, on_delete=models.CASCADE, related_name="messages")
    direction = models.CharField(max_length=3, choices=DIRECTIONS, default=IN)
    from_email = models.EmailField()
    from_name = models.CharField(max_length=120, blank=True)
    to = models.TextField(blank=True)
    cc = models.TextField(blank=True)
    subject = models.CharField(max_length=255, blank=True)
    body = models.TextField(blank=True)
    html = models.TextField(blank=True, help_text="The designed version, shown in HQ as the person sees it.")
    message_id = models.CharField(max_length=255, blank=True, db_index=True)
    in_reply_to = models.CharField(max_length=255, blank=True)
    references = models.TextField(blank=True)
    sent_by = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["created", "id"]

    def __str__(self):
        return f"{self.get_direction_display()}: {self.subject}"

    @property
    def who(self):
        if self.direction == self.OUT:
            return (self.sent_by.get_full_name() if self.sent_by else "") or "Zen Edits"
        return self.from_name or self.from_email

    @property
    def initials(self):
        if self.direction == self.OUT:
            return initials_for(self.sent_by.get_full_name() if self.sent_by else "Zen Edits", "ZE")
        return initials_for(self.from_name, self.from_email)

    @property
    def hue(self):
        return 228 if self.direction == self.OUT else hue_for(self.from_email)


class MailAttachment(models.Model):
    message = models.ForeignKey(MailMessage, on_delete=models.CASCADE, related_name="attachments")
    name = models.CharField(max_length=255)
    key = models.CharField(max_length=500)
    size = models.PositiveIntegerField(default=0)
    content_type = models.CharField(max_length=120, blank=True)
    content_id = models.CharField(max_length=255, blank=True, help_text="Set for pictures shown inside the email itself.")

    def __str__(self):
        return self.name


class MailTemplate(models.Model):
    """A saved email the team can start from in HQ: new mail or a reply. {name} becomes the person's first name."""

    name = models.CharField(max_length=80, help_text="Only the team sees this, e.g. 'Free test ready'.")
    subject = models.CharField(max_length=200, blank=True)
    body = models.TextField()
    button_text = models.CharField(max_length=60, blank=True)
    button_url = models.URLField(blank=True)
    order = models.PositiveIntegerField(default=0)
    updated = models.DateTimeField(auto_now=True)
    # Templates with the same set name take turns: each new mail gets the one used longest ago, so the
    # same text never goes to many people one after another.
    rotation = models.CharField(
        "set", max_length=80, blank=True,
        help_text="Give a few versions of the same mail one set name, like 'Studio introduction'. They take turns.",
    )
    sent_count = models.PositiveIntegerField(default=0)
    last_sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["order", "name"]

    def __str__(self):
        return self.name

    @classmethod
    def next_in(cls, rotation):
        """The version of a set to use now: never sent, or sent longest ago."""
        return (
            cls.objects.filter(rotation=rotation)
            .order_by(models.F("last_sent_at").asc(nulls_first=True), "order", "pk")
            .first()
        )

    def mark_sent(self):
        from django.utils import timezone

        MailTemplate.objects.filter(pk=self.pk).update(sent_count=models.F("sent_count") + 1, last_sent_at=timezone.now())


class SendKey(models.Model):
    """One key per mail form shown in HQ. A mail is sent only if its key goes in here first, so a
    double click (or the form sent twice) can never send the same mail twice."""

    key = models.CharField(max_length=40, unique=True)
    created = models.DateTimeField(auto_now_add=True)

    @classmethod
    def claim(cls, key):
        """True the first time a key is used; False for every repeat (or a key that isn't one)."""
        import re

        from django.db import IntegrityError, transaction

        if not key or not re.fullmatch(r"[A-Za-z0-9_-]{16,40}", key):
            return True  # an old page without a key: send as before
        try:
            with transaction.atomic():
                cls.objects.create(key=key)
        except IntegrityError:
            return False
        return True

