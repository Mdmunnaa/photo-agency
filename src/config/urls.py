from django.contrib import admin
from django.contrib.sitemaps.views import sitemap
from django.urls import include, path
from django.views.generic import TemplateView

from studio.sitemaps import ServiceSitemap, StaticSitemap
from hq.views import unsubscribe
from studio.views import media, setup_admin

admin.site.site_header = "Kroma Post admin"
admin.site.site_title = "Kroma Post"
admin.site.index_title = "Website content and requests"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("sitemap.xml", sitemap, {"sitemaps": {"pages": StaticSitemap, "services": ServiceSitemap}}, name="sitemap"),
    path("robots.txt", TemplateView.as_view(template_name="robots.txt", content_type="text/plain")),
    path("media/<path:name>", media, name="media"),
    path("setup/<str:token>/", setup_admin, name="setup_admin"),
    path("hq/", include("hq.urls")),
    path("unsubscribe/<str:token>/", unsubscribe, name="unsubscribe"),
    path("", include("portal.urls")),
    path("", include("studio.urls")),
]

handler404 = "studio.views.page_not_found"
handler500 = "studio.views.server_error"
