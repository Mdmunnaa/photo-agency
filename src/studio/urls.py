from django.urls import path

from . import views

app_name = "studio"

urlpatterns = [
    path("", views.home, name="home"),
    path("services/", views.services, name="services"),
    path("services/<slug:slug>/", views.service_detail, name="service_detail"),
    path("work/", views.work, name="work"),
    path("pricing/", views.pricing, name="pricing"),
    path("photo-editing-outsourcing/", views.outsourcing, name="outsourcing"),
    path("product-photo-editing/", views.product_photo_editing, name="product_photo_editing"),
    path("clothing-photo-editing/", views.clothing_photo_editing, name="clothing_photo_editing"),
    path("image-masking-service/", views.image_masking, name="image_masking"),
    path("guides/", views.guides, name="guides"),
    path("guides/<slug:slug>/", views.guide_detail, name="guide_detail"),
    path("how-we-work/", views.Page.as_view(template_name="studio/process.html"), name="process"),
    path("about/", views.about, name="about"),
    path("faq/", views.faq, name="faq"),
    path("free-test/", views.free_test, name="free_test"),
    path("free-test/thanks/", views.Page.as_view(template_name="studio/free_test_thanks.html"), name="free_test_thanks"),
    path("contact/", views.contact, name="contact"),
    path("contact/thanks/", views.Page.as_view(template_name="studio/contact_thanks.html"), name="contact_thanks"),
    path("privacy/", views.Page.as_view(template_name="studio/legal/privacy.html"), name="privacy"),
    path("terms/", views.Page.as_view(template_name="studio/legal/terms.html"), name="terms"),
    path("refunds/", views.Page.as_view(template_name="studio/legal/refunds.html"), name="refunds"),
]
