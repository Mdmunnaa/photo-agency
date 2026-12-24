from django.contrib import admin
from django.contrib.sitemaps.views import sitemap
from django.urls import include, path, re_path
from django.views.generic import TemplateView

from studio.sitemaps import GuideSitemap, ServiceSitemap, StaticSitemap
from hq.views import unsubscribe
from studio.agents import llms_txt
from studio.views import indexnow_key, media, setup_admin

from django.contrib.admin.forms import AdminAuthenticationForm  # noqa: E402

from studio.limits import LimitedLogin  # noqa: E402


class AdminLoginForm(LimitedLogin, AdminAuthenticationForm):
    """/admin/ log-in, with the same limit on wrong passwords as the client portal."""


admin.site.login_form = AdminLoginForm
admin.site.site_header = "Zen Edits admin"
admin.site.site_title = "Zen Edits"
admin.site.index_title = "Website content and requests"

urlpatterns = [
    path("admin/", admin.site.urls),
    re_path(r"^(?P<key>[0-9a-f]{32})\.txt$", indexnow_key, name="indexnow_key"),
    path("sitemap.xml", sitemap, {"sitemaps": {"pages": StaticSitemap, "services": ServiceSitemap, "guides": GuideSitemap}}, name="sitemap"),
    path("robots.txt", TemplateView.as_view(template_name="robots.txt", content_type="text/plain")),
    path("llms.txt", llms_txt, name="llms_txt"),
    path("media/<path:name>", media, name="media"),
    path("setup/<str:token>/", setup_admin, name="setup_admin"),
    path("hq/", include("hq.urls")),
    path("unsubscribe/<str:token>/", unsubscribe, name="unsubscribe"),
    path("", include("portal.urls")),
    path("", include("studio.urls")),
]

handler404 = "studio.views.page_not_found"
handler500 = "studio.views.server_error"
