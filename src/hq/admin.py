from django.contrib import admin

from .models import Campaign, Contact


@admin.register(Contact)
class ContactAdmin(admin.ModelAdmin):
    list_display = ["email", "name", "company", "source", "subscribed", "created"]
    list_filter = ["subscribed", "source"]
    search_fields = ["email", "name", "company"]


@admin.register(Campaign)
class CampaignAdmin(admin.ModelAdmin):
    list_display = ["subject", "status", "sent_count", "total", "created"]
    list_filter = ["status"]
