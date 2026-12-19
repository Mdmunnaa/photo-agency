from django.apps import AppConfig


class StudioConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "studio"

    def ready(self):
        from django.db.models.signals import post_delete, post_save

        from . import middleware
        from .models import FAQ, PortfolioItem, Service, ServicePrice, TeamMember, Testimonial

        # An edit in the admin shows on the public pages straight away (on this server instance;
        # others catch up within PAGE_CACHE_SECONDS).
        def forget_pages(instance=None, **kwargs):
            middleware.clear()
            if instance is not None and not kwargs.get("raw"):
                from . import indexnow

                indexnow.notify_change(instance)

        for model in (Service, ServicePrice, PortfolioItem, FAQ, TeamMember, Testimonial):
            post_save.connect(forget_pages, sender=model, dispatch_uid=f"page-cache-{model.__name__}-save")
            post_delete.connect(forget_pages, sender=model, dispatch_uid=f"page-cache-{model.__name__}-delete")
