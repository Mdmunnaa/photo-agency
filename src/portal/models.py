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
    is_free_test = models.BooleanField("free test", default=False)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)
    last_message_at = models.DateTimeField(null=True, blank=True, db_index=True)
    last_client_message_at = models.DateTimeField(null=True, blank=True)
    last_staff_message_at = models.DateTimeField(null=True, blank=True)
    client_read_at = models.DateTimeField(null=True, blank=True)
    staff_read_at = models.DateTimeField(null=True, blank=True)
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

    def open_quote(self):
        return self.quotes.filter(status=Quote.Status.SENT).order_by("-created").first()

    def free_test_full(self):
        """A free test takes one photo, until the client approves a quote for the rest."""
        return (
            self.is_free_test
            and self.client_files().count() >= self.FREE_TEST_PHOTOS
            and not self.quotes.filter(status=Quote.Status.APPROVED).exists()
        )

    def has_finals(self):
        return self.files.filter(is_final=True, is_uploaded=True).exists()

    def progress(self):
        """Steps shown at the top of the chat: (label, state) with state done / current / todo."""
        approved = self.quotes.filter(status=Quote.Status.APPROVED).exists()
        delivered = self.has_finals() or self.status in (self.Status.DELIVERED, self.Status.CLOSED)
        paid = bool(self.paid_at)
        if self.is_free_test:
            got_photo = self.client_files().exists()
            sample_back = self.files.filter(from_staff=True, is_uploaded=True).exists()
            steps = [("Free photo", got_photo), ("Sample back", sample_back), ("Quote approved", approved),
                     ("Delivered", delivered), ("Paid", paid)]
        else:
            steps = [("Request", True), ("Quote approved", approved), ("Retouching", delivered),
                     ("Delivered", delivered), ("Paid", paid)]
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


class Message(models.Model):
    class Kind(models.TextChoices):
        TEXT = "text", "Message"
        QUOTE = "quote", "Quote"
        EVENT = "event", "Update"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="messages")
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.TEXT)
    quote = models.ForeignKey(Quote, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    from_staff = models.BooleanField(default=False)
    body = models.TextField(blank=True)
    created = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["created", "id"]

    def __str__(self):
        return f"{self.project}: {self.body[:40]}"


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
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created", "id"]

    def __str__(self):
        return self.name

    IMAGE_EXTENSIONS = ("JPG", "JPEG", "PNG", "WEBP", "GIF")
    MAX_THUMB_BYTES = 25 * 1024 * 1024

    @property
    def is_image(self):
        """Small enough, browser-friendly images get a thumbnail in the chat."""
        return self.extension in self.IMAGE_EXTENSIONS and 0 < self.size <= self.MAX_THUMB_BYTES

    def locked_for(self, user):
        return self.is_final and not self.project.paid_at and not user.is_staff

    def get_view_url(self):
        return reverse("portal:download", args=[self.pk]) + "?inline=1"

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
