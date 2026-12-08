from django.core.validators import FileExtensionValidator
from django.db import models
from django.urls import reverse


# Plain file fields for images, so the site doesn't need Pillow (keeps the
# Cloudflare Worker small).
IMAGE_TYPES = FileExtensionValidator(["jpg", "jpeg", "png", "webp", "gif", "avif"])


class Service(models.Model):
    """One kind of retouching work, e.g. ghost mannequin. Each gets its own page."""

    title = models.CharField(max_length=120)
    slug = models.SlugField(unique=True)
    tab_label = models.CharField(
        max_length=40, help_text="Short name for filter buttons, e.g. 'Clothing'."
    )
    color = models.CharField(
        max_length=7, default="#383D96", help_text="Swatch color used for this service (hex)."
    )
    summary = models.CharField(max_length=220, help_text="One or two sentences for cards and lists.")
    intro = models.TextField(help_text="Opening paragraph on the service page.")
    included = models.TextField(help_text="What we do, one item per line.")
    deliverables = models.CharField(max_length=200, help_text="File types you send back.")
    turnaround = models.CharField(max_length=80, default="Usually back in 24 hours")
    ideal_for = models.CharField(max_length=200)
    image = models.FileField(upload_to="services/", blank=True, validators=[IMAGE_TYPES])
    image_url = models.URLField(blank=True, help_text="Used when no image is uploaded.")
    order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["order", "title"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("studio:service_detail", args=[self.slug])

    @property
    def image_src(self):
        return self.image.url if self.image else self.image_url

    @property
    def included_list(self):
        return [line.strip() for line in self.included.splitlines() if line.strip()]


class PortfolioItemQuerySet(models.QuerySet):
    def for_display(self):
        """Show your real work. Fall back to demo pairs only while you have none."""
        real = self.filter(is_demo=False)
        return real if real.exists() else self.filter(is_demo=True)


class PortfolioItem(models.Model):
    """A before/after pair. Upload both images in the admin."""

    title = models.CharField(max_length=120)
    service = models.ForeignKey(Service, on_delete=models.CASCADE, related_name="portfolio_items")
    before_image = models.FileField(upload_to="work/", blank=True, validators=[IMAGE_TYPES])
    after_image = models.FileField(upload_to="work/", blank=True, validators=[IMAGE_TYPES])
    before_url = models.URLField(blank=True)
    after_url = models.URLField(blank=True)
    raw_look = models.BooleanField(
        default=False,
        help_text="Demo only: makes the 'before' look flat and dull with a filter. "
        "Leave off for real before/after photos.",
    )
    file_name = models.CharField(max_length=80, blank=True, help_text="Shown above the photo, e.g. jacket_014.psd")
    pen_path = models.TextField(
        blank=True,
        help_text="Optional, for the home page hero: an SVG path (the 'd' value) drawn on an 800x600 canvas, "
        "shown when visitors switch on the 'Pen path' layer.",
    )
    what_we_did = models.TextField(blank=True, help_text="One step per line.")
    turnaround = models.CharField(max_length=80, blank=True)
    featured = models.BooleanField(default=False, help_text="Show in the home page hero.")
    is_demo = models.BooleanField(
        default=False,
        help_text="Demo pairs are hidden automatically as soon as you add one real pair.",
    )
    order = models.PositiveIntegerField(default=0)
    created = models.DateTimeField(auto_now_add=True)

    objects = PortfolioItemQuerySet.as_manager()

    class Meta:
        ordering = ["order", "-created"]

    def __str__(self):
        return self.title

    @property
    def before_src(self):
        return self.before_image.url if self.before_image else self.before_url

    @property
    def after_src(self):
        return self.after_image.url if self.after_image else self.after_url

    @property
    def steps(self):
        return [line.strip() for line in self.what_we_did.splitlines() if line.strip()]


class FAQ(models.Model):
    TOPICS = [
        ("files", "Sending files"),
        ("work", "The work"),
        ("pricing", "Pricing and payment"),
        ("privacy", "Privacy"),
    ]
    question = models.CharField(max_length=200)
    answer = models.TextField()
    topic = models.CharField(max_length=20, choices=TOPICS, default="work")
    show_on_home = models.BooleanField(default=False)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]
        verbose_name = "FAQ"
        verbose_name_plural = "FAQs"

    def __str__(self):
        return self.question


class TeamMember(models.Model):
    name = models.CharField(max_length=80, blank=True)
    role = models.CharField(max_length=80)
    bio = models.TextField(blank=True)
    photo = models.FileField(upload_to="team/", blank=True, validators=[IMAGE_TYPES])
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.name or self.role

    @property
    def initials(self):
        source = self.name or self.role
        return "".join(part[0] for part in source.split()[:2]).upper()


class TrialRequest(models.Model):
    STATUS = [
        ("new", "New"),
        ("working", "Working on it"),
        ("sent", "Test sent"),
        ("won", "Became a client"),
        ("lost", "No reply / not a fit"),
    ]
    VOLUMES = [
        ("once", "Just this one batch"),
        ("lt100", "Under 100 a month"),
        ("100-500", "100 to 500 a month"),
        ("500-2000", "500 to 2,000 a month"),
        ("gt2000", "More than 2,000 a month"),
    ]
    name = models.CharField(max_length=120)
    email = models.EmailField()
    company = models.CharField(max_length=160, blank=True)
    website = models.CharField(max_length=200, blank=True)
    service = models.ForeignKey(Service, on_delete=models.SET_NULL, null=True, blank=True)
    volume = models.CharField(max_length=20, choices=VOLUMES, default="once")
    photos_link = models.URLField(blank=True)
    notes = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS, default="new")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return f"{self.name} <{self.email}>"


class TrialFile(models.Model):
    request = models.ForeignKey(TrialRequest, on_delete=models.CASCADE, related_name="files")
    file = models.FileField(upload_to="trials/%Y/%m/")

    def __str__(self):
        return self.file.name


class ContactMessage(models.Model):
    name = models.CharField(max_length=120)
    email = models.EmailField()
    subject = models.CharField(max_length=160, blank=True)
    message = models.TextField()
    handled = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return f"{self.name}: {self.subject or self.message[:40]}"
