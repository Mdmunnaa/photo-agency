from django.contrib import admin
from django.utils.html import format_html

from .models import FAQ, ContactMessage, PortfolioItem, Service, ServicePrice, TeamMember, Testimonial, TrialFile, TrialRequest


def thumb(src, size=64):
    if not src:
        return "-"
    return format_html('<img src="{}" style="height:{}px;width:auto;border-radius:3px">', src, size)


class ServicePriceInline(admin.TabularInline):
    model = ServicePrice
    extra = 0
    fields = ("label", "note", "simple", "order")
    verbose_name_plural = "Starting prices per photo (shown on the site as \"from\" prices)"


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    inlines = [ServicePriceInline]
    list_display = ("title", "tab_label", "swatch", "from_price_display", "order", "is_active")
    list_editable = ("order", "is_active")
    prepopulated_fields = {"slug": ("title",)}

    @admin.display(description="From")
    def from_price_display(self, obj):
        price = obj.from_price
        return f"${price}" if price is not None else "-"

    @admin.display(description="Color")
    def swatch(self, obj):
        return format_html(
            '<span style="display:inline-block;width:18px;height:18px;border-radius:2px;background:{}"></span>',
            obj.color,
        )


@admin.register(PortfolioItem)
class PortfolioItemAdmin(admin.ModelAdmin):
    list_display = ("title", "service", "before_thumb", "after_thumb", "featured", "is_demo", "order")
    list_filter = ("service", "is_demo", "featured")
    list_editable = ("featured", "order")
    fieldsets = (
        (None, {"fields": ("title", "service", "what_we_did", "turnaround", "featured", "order")}),
        ("Hero extras", {"classes": ("collapse",), "fields": ("pen_path",)}),
        ("Photos", {
            "description": "Upload the original and the retouched version of the same photo.",
            "fields": ("before_image", "after_image"),
        }),
        ("Demo settings (ignore for real work)", {
            "classes": ("collapse",),
            "fields": ("is_demo", "before_url", "after_url", "raw_look"),
        }),
    )

    @admin.display(description="Before")
    def before_thumb(self, obj):
        return thumb(obj.before_src)

    @admin.display(description="After")
    def after_thumb(self, obj):
        return thumb(obj.after_src)


@admin.register(FAQ)
class FAQAdmin(admin.ModelAdmin):
    list_display = ("question", "topic", "show_on_home", "order")
    list_filter = ("topic", "show_on_home")
    list_editable = ("show_on_home", "order")


@admin.register(Testimonial)
class TestimonialAdmin(admin.ModelAdmin):
    list_display = ("name", "role", "country", "client", "permission", "is_published", "order", "created")
    list_editable = ("is_published", "order")
    list_filter = ("is_published", "permission")
    fields = ("quote", "name", "role", "country", "client", "permission", "is_published", "order")
    readonly_fields = ("client",)


@admin.register(TeamMember)
class TeamMemberAdmin(admin.ModelAdmin):
    list_display = ("__str__", "role", "order")
    list_editable = ("order",)


class TrialFileInline(admin.TabularInline):
    model = TrialFile
    extra = 0
    readonly_fields = ("preview",)

    def preview(self, obj):
        if obj.file and obj.file.name.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
            return format_html('<a href="{0}" target="_blank">{1}</a>', obj.file.url, thumb(obj.file.url, 90))
        return format_html('<a href="{}" target="_blank">Download</a>', obj.file.url) if obj.file else "-"


@admin.register(TrialRequest)
class TrialRequestAdmin(admin.ModelAdmin):
    list_display = ("name", "email", "service", "volume", "file_count", "status", "created")
    list_filter = ("status", "service", "volume")
    list_editable = ("status",)
    search_fields = ("name", "email", "company", "website")
    readonly_fields = ("created",)
    inlines = [TrialFileInline]

    @admin.display(description="Files")
    def file_count(self, obj):
        return obj.files.count()


@admin.register(ContactMessage)
class ContactMessageAdmin(admin.ModelAdmin):
    list_display = ("name", "email", "subject", "handled", "created")
    list_filter = ("handled",)
    list_editable = ("handled",)
    search_fields = ("name", "email", "subject", "message")
    readonly_fields = ("created",)
