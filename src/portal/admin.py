from django.contrib import admin

from .models import Attachment, ClientProfile, Message, Project


class MessageInline(admin.TabularInline):
    model = Message
    extra = 0
    fields = ["created", "from_staff", "sender", "body"]
    readonly_fields = ["created"]


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ["title", "client", "status", "last_message_at"]
    list_filter = ["status"]
    search_fields = ["title", "client__email"]
    inlines = [MessageInline]


@admin.register(Attachment)
class AttachmentAdmin(admin.ModelAdmin):
    list_display = ["name", "project", "size", "from_staff", "is_uploaded", "created"]
    list_filter = ["from_staff", "is_uploaded"]
    search_fields = ["name", "project__title"]


@admin.register(ClientProfile)
class ClientProfileAdmin(admin.ModelAdmin):
    list_display = ["user", "company", "created"]
    search_fields = ["user__email", "company"]
