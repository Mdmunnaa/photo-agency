import uuid

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone


class ClientProfile(models.Model):
    """Extra details for a client account. The login itself is Django's User."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="client_profile")
    company = models.CharField(max_length=120, blank=True)
    google_sub = models.CharField("Google account ID", max_length=64, blank=True, db_index=True)
    created = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.user.email or self.user.username


class Project(models.Model):
    """One job for one client, with its own chat and files."""

    class Status(models.TextChoices):
        NEW = "new", "New"
        IN_PROGRESS = "in_progress", "In progress"
        DELIVERED = "delivered", "Delivered"
        CLOSED = "closed", "Closed"

    client = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="projects")
    title = models.CharField(max_length=120)
    service = models.ForeignKey("studio.Service", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.NEW)
    deadline = models.DateTimeField(
        "delivery deadline", null=True, blank=True, db_index=True,
        help_text="Set from the approved quote's delivery date, or 24 hours after a free test comes in. Staff can change it.",
    )
    is_free_test = models.BooleanField("free test", default=False)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)
    last_message_at = models.DateTimeField(null=True, blank=True, db_index=True)
    last_client_message_at = models.DateTimeField(null=True, blank=True)
    last_staff_message_at = models.DateTimeField(null=True, blank=True)
    client_read_at = models.DateTimeField(null=True, blank=True)
    staff_read_at = models.DateTimeField(null=True, blank=True)
    chat_changed_at = models.DateTimeField(null=True, blank=True, help_text="Last edit, delete or change-request update in the chat.")
    paid_at = models.DateTimeField("payment confirmed", null=True, blank=True)

    class Meta:
        ordering = ["-last_message_at", "-created"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("portal:project", args=[self.pk])

    def get_hq_url(self):
        return reverse("hq:project", args=[self.pk])

    @property
    def unread_for_client(self):
        return bool(self.last_staff_message_at and (not self.client_read_at or self.client_read_at < self.last_staff_message_at))

    @property
    def unread_for_staff(self):
        return bool(self.last_client_message_at and (not self.staff_read_at or self.staff_read_at < self.last_client_message_at))

    FREE_TEST_PHOTOS = 1

    def client_files(self):
        return self.files.filter(from_staff=False, is_uploaded=True)

    def approved_quote(self):
        return self.quotes.filter(status=Quote.Status.APPROVED).order_by("-approved_at").first()

    def locks_studio_files(self):
        """Files the studio sends now are final files, locked until paid: a quote is approved and the job isn't paid in full."""
        return not self.paid_at and self.quotes.filter(status="approved").exists()

    def open_quote(self):
        return self.quotes.filter(status=Quote.Status.SENT).order_by("-created").first()

    def free_test_full(self):
        """A free test takes one photo, until the client approves a quote for the rest."""
        return (
            self.is_free_test
            and self.client_files().count() >= self.FREE_TEST_PHOTOS
            and not self.quotes.filter(status=Quote.Status.APPROVED).exists()
        )

    def deadline_from_quote(self, quote):
        """End of the quote's delivery day, studio time."""
        from datetime import datetime, time

        if quote and quote.delivery_date:
            self.deadline = timezone.make_aware(datetime.combine(quote.delivery_date, time(23, 59)))
        return self.deadline

    def has_finals(self):
        return self.files.filter(is_final=True, is_uploaded=True).exists()

    def received_cents(self):
        """Money confirmed as received, from payment requests."""
        total = self.payments.filter(status=Payment.Status.CONFIRMED).aggregate(s=models.Sum("amount_cents"))["s"]
        return total or 0

    def money_summary(self, quote=None):
        """Total, received and due for the approved quote (amounts in cents), or None without one."""
        quote = quote or self.approved_quote()
        if not quote:
            return None
        received = self.received_cents()
        return {"total": quote.total_cents, "received": received, "due": max(quote.total_cents - received, 0)}

    def progress(self, quote=None):
        """Steps shown at the top of the chat: (label, state) with state done / current / todo."""
        quote = self.approved_quote() if quote is None else (quote or None)
        approved = bool(quote)
        delivered = self.has_finals() or self.status in (self.Status.DELIVERED, self.Status.CLOSED)
        paid = bool(self.paid_at)
        advance = quote.advance_percent if quote else 0
        if advance >= 100:
            work = [("Paid", paid), ("Retouching", delivered), ("Delivered", delivered)]
        elif advance:
            got_advance = paid or self.payments.filter(status=Payment.Status.CONFIRMED).exists()
            work = [("Advance paid", got_advance), ("Retouching", delivered), ("Delivered", delivered), ("Paid", paid)]
        else:
            work = [("Retouching", delivered), ("Delivered", delivered), ("Paid", paid)]
        if self.is_free_test:
            got_photo = self.client_files().exists()
            sample_back = self.files.filter(from_staff=True, is_uploaded=True).exists()
            steps = [("Free photo", got_photo), ("Sample back", sample_back), ("Quote approved", approved)]
            steps += [st for st in work if st[0] != "Retouching"]
        else:
            steps = [("Request", True), ("Quote approved", approved)] + work
        out, current_given = [], False
        for label, done in steps:
            if done:
                out.append((label, "done"))
            elif not current_given:
                out.append((label, "current"))
                current_given = True
            else:
                out.append((label, "todo"))
        return out

    def can_view(self, user):
        return user.is_authenticated and (user.is_staff or user.pk == self.client_id)

    def mark_read(self, user):
        field = "staff_read_at" if user.is_staff else "client_read_at"
        Project.objects.filter(pk=self.pk).update(**{field: timezone.now()})


class Quote(models.Model):
    """A price for a project. Staff write it; the client only approves it."""

    class Status(models.TextChoices):
        SENT = "sent", "Waiting for approval"
        APPROVED = "approved", "Approved"
        REPLACED = "replaced", "Replaced by a newer quote"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="quotes")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    photos = models.PositiveIntegerField()
    price_cents = models.PositiveIntegerField("price per photo (cents)")
    extras_cents = models.PositiveIntegerField("extras (cents)", default=0)
    extras_note = models.CharField(max_length=120, blank=True)
    total_cents = models.PositiveIntegerField("total (cents)")
    delivery_date = models.DateField(null=True, blank=True)
    note = models.TextField(blank=True)
    advance_percent = models.PositiveSmallIntegerField("advance before work starts (%)", default=0)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.SENT)
    created = models.DateTimeField(auto_now_add=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return f"{self.number} for {self.project}"

    @property
    def number(self):
        return f"Q-{self.pk:04d}"

    @staticmethod
    def money(cents):
        return f"${cents // 100:,}.{cents % 100:02d}"

    @property
    def price(self):
        return self.money(self.price_cents)

    @property
    def subtotal(self):
        return self.money(self.photos * self.price_cents)

    @property
    def extras(self):
        return self.money(self.extras_cents)

    @property
    def total(self):
        return self.money(self.total_cents)

    @property
    def advance_cents(self):
        return (self.total_cents * self.advance_percent + 50) // 100

    @property
    def advance(self):
        return self.money(self.advance_cents)

    @property
    def rest(self):
        return self.money(self.total_cents - self.advance_cents)


class PaymentSettings(models.Model):
    """How clients pay. One row, edited in HQ under Payments."""

    ADVANCE_CHOICES = [(0, "No advance"), (25, "25%"), (50, "50%"), (100, "100%, paid before work starts")]

    card_link = models.URLField(
        "card and PayPal link", max_length=500, blank=True,
        help_text="A Payoneer payment link (or any checkout link). Used for requests that don't have a link of their own.",
    )
    bank_details = models.TextField(
        "bank transfer details", blank=True,
        help_text="Shown to clients who choose a bank transfer: account name, account number, bank, branch address, SWIFT code.",
    )
    instructions = models.TextField(
        "note under every payment request", blank=True,
        help_text="For example: Card and PayPal payments are processed securely by Payoneer.",
    )
    default_advance = models.PositiveSmallIntegerField("advance on new quotes", choices=ADVANCE_CHOICES, default=50)
    invoice_details = models.TextField(
        "business details on invoices", blank=True,
        help_text="Printed under the studio name on every invoice and receipt: legal name, address, trade license or tax number.",
    )
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "payment settings"
        verbose_name_plural = "payment settings"

    def __str__(self):
        return "Payment settings"

    @classmethod
    def load(cls):
        obj = cls.objects.filter(pk=1).first()
        return obj or cls(pk=1)

    @property
    def ready(self):
        return bool(self.card_link or self.bank_details)


class Payment(models.Model):
    """A request for money on a project: an advance, the balance, or the full amount."""

    class Kind(models.TextChoices):
        ADVANCE = "advance", "Advance"
        BALANCE = "balance", "Balance"
        FULL = "full", "Full payment"
        OTHER = "other", "Payment"

    class Status(models.TextChoices):
        REQUESTED = "requested", "Waiting for payment"
        REPORTED = "reported", "Client says it's paid"
        CONFIRMED = "confirmed", "Received"
        CANCELLED = "cancelled", "Cancelled"

    class Method(models.TextChoices):
        CARD = "card", "Card or PayPal"
        BANK = "bank", "Bank transfer"
        OTHER = "other", "Other"

    OPEN = (Status.REQUESTED, Status.REPORTED)

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="payments")
    quote = models.ForeignKey(Quote, on_delete=models.SET_NULL, null=True, blank=True, related_name="payments")
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.OTHER)
    amount_cents = models.PositiveIntegerField("amount (cents)")
    note = models.CharField("what it's for", max_length=200, blank=True)
    pay_link = models.URLField("card and PayPal link", max_length=500, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.REQUESTED, db_index=True)
    method = models.CharField(max_length=10, choices=Method.choices, blank=True)
    reference = models.CharField("client's payment reference", max_length=120, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    reported_at = models.DateTimeField(null=True, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    confirmed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return f"{self.number}: {self.amount} for {self.project}"

    @property
    def number(self):
        return f"P-{self.pk:04d}" if self.pk else "P-new"

    @property
    def amount(self):
        return Quote.money(self.amount_cents)

    @property
    def label(self):
        return "Advance payment" if self.kind == self.Kind.ADVANCE else (
            "Balance" if self.kind == self.Kind.BALANCE else self.get_kind_display())

    @property
    def is_open(self):
        return self.status in self.OPEN

    @property
    def method_text(self):
        """How the client paid, as it reads in a sentence."""
        return {"card": "card or PayPal", "bank": "bank transfer", "other": "another way"}.get(self.method, "")

    def link(self, pay_settings=None):
        return self.pay_link or (pay_settings or PaymentSettings.load()).card_link


class Message(models.Model):
    class Kind(models.TextChoices):
        TEXT = "text", "Message"
        QUOTE = "quote", "Quote"
        PAYMENT = "payment", "Payment request"
        EVENT = "event", "Update"
        CHANGE = "change", "Change request"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="messages")
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.TEXT)
    quote = models.ForeignKey(Quote, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    payment = models.ForeignKey(Payment, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    from_staff = models.BooleanField(default=False)
    body = models.TextField(blank=True)
    created = models.DateTimeField(auto_now_add=True, db_index=True)
    # Replies, change requests on a delivered photo, edits and deletes.
    reply_to = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    about_file = models.ForeignKey("Attachment", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    edited_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    resolved_at = models.DateTimeField("change done", null=True, blank=True)
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    changed_at = models.DateTimeField(null=True, blank=True, db_index=True, help_text="Last edit, delete or status change.")

    EDIT_MINUTES = 15

    class Meta:
        ordering = ["created", "id"]

    def __str__(self):
        return f"{self.project}: {self.body[:40]}"

    def can_edit(self, user):
        """Your own text or change request, for a short while after sending."""
        from django.utils import timezone

        return (
            user.is_authenticated and self.sender_id == user.pk and not self.deleted_at
            and self.kind in (self.Kind.TEXT, self.Kind.CHANGE)
            and (timezone.now() - self.created).total_seconds() < self.EDIT_MINUTES * 60
        )

    @property
    def snippet(self):
        """A short line for a reply's quote: the text, else what was attached."""
        if self.deleted_at:
            return "Deleted message"
        if self.body:
            return " ".join(self.body.split())[:120]
        if self.kind == self.Kind.QUOTE:
            return "Quote"
        if self.kind == self.Kind.PAYMENT:
            return "Payment request"
        files = list(self.attachments.all())
        if files:
            return files[0].name + (f" and {len(files) - 1} more" if len(files) > 1 else "")
        return ""


def human_size(n):
    for unit in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "bytes" else f"{n:.1f} {unit}"
        n /= 1024


class Attachment(models.Model):
    """A file in a project, kept exactly as uploaded."""

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="files")
    message = models.ForeignKey(Message, on_delete=models.CASCADE, null=True, blank=True, related_name="attachments")
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    from_staff = models.BooleanField(default=False)
    name = models.CharField("original file name", max_length=255)
    key = models.CharField("stored as", max_length=500, unique=True)
    size = models.BigIntegerField(default=0)
    content_type = models.CharField(max_length=120, blank=True)
    is_uploaded = models.BooleanField(default=False)
    is_final = models.BooleanField("final file, locked until paid", default=False)
    thumb_key = models.CharField("small preview stored as", max_length=520, blank=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created", "id"]

    def __str__(self):
        return self.name

    IMAGE_EXTENSIONS = ("JPG", "JPEG", "PNG", "WEBP", "GIF", "AVIF")
    # Without a preview, only images this small are shown in the chat (the original is loaded).
    MAX_INLINE_BYTES = 3 * 1024 * 1024

    @property
    def is_image(self):
        """A browser can open the original as a picture."""
        return self.extension in self.IMAGE_EXTENSIONS and self.size > 0

    @property
    def has_preview(self):
        """Shown as a picture in the chat: from its small preview, or the original when that is small."""
        return bool(self.thumb_key) or (self.is_image and self.size <= self.MAX_INLINE_BYTES)

    def get_preview_url(self):
        if self.thumb_key:
            return reverse("portal:thumb", args=[self.pk])
        return self.get_view_url()

    def locked_for(self, user):
        return self.is_final and not self.project.paid_at and not user.is_staff

    def get_view_url(self):
        """The original, opened in the browser when it's an image (downloaded otherwise)."""
        return reverse("portal:download", args=[self.pk]) + ("?inline=1" if self.is_image else "")

    @property
    def human_size(self):
        return human_size(self.size)

    @property
    def extension(self):
        return self.name.rsplit(".", 1)[-1].upper()[:5] if "." in self.name else "FILE"

    def get_download_url(self):
        return reverse("portal:download", args=[self.pk])

    @staticmethod
    def new_key(project, filename):
        from django.core.files.storage import default_storage

        safe = default_storage.get_valid_name(filename)[:150] or "file"
        return f"portal/{project.pk}/{uuid.uuid4().hex}/{safe}"
